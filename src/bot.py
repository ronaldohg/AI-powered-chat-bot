import logging
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, ContextTypes, filters
from huggingface_hub import InferenceClient
import os
import sys
from dotenv import load_dotenv
from openai import OpenAI
import google.generativeai as genai

# Agregar el directorio raíz del proyecto al path
project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, project_root)

from config.config import SYMBOL, TIMEFRAME, NUM_BARS, RSI_PERIOD, BB_PERIOD, BB_STD

# Configurar logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('bot.log'),
        logging.StreamHandler()
    ]
)

logger = logging.getLogger(__name__)

# Obtener la ruta del directorio raíz del proyecto

"""
Explicación:
1. __file__ → ruta completa de trading_bot.py (ej: /ruta/crypto-trading-bot/src/trading_bot.py)
2. os.path.abspath(__file__) → asegura ruta absoluta
3. os.path.dirname() una vez → obtiene carpeta 'src' 
4. os.path.dirname() segunda vez → obtiene carpeta raíz 'crypto-trading-bot'
"""

# Cargar el archivo .env desde la raíz del proyecto
env_path = os.path.join(project_root, '.env')

load_dotenv(env_path)

# Retrieve your API keys from environment variables
TELEGRAM_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY')

# Configure the Gemini client
genai.configure(api_key=GEMINI_API_KEY)
model = genai.GenerativeModel('gemini-2.5-flash')
chat = model.start_chat(history=[])

# Define a command handler for the /start command
async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text('Hello! I am a bot powered by Google Gemini. Send me a message and I will try to answer intelligently!')

# Define a function to handle incoming text messages
async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_message = update.message.text
    
    # Send a "typing" action to show the bot is working
    await update.message.chat.send_action(action="typing")
    
    try:
        # Get a response from the Gemini model
        response = chat.send_message(user_message)
        # Reply to the user with the Gemini-generated text
        await update.message.reply_text(response.text)
    except Exception as e:
        print(f"An error occurred: {e}")
        await update.message.reply_text("Sorry, I encountered an error processing your request.")

def main() -> None:
    # Create the Application and pass it your bot's token
    application = Application.builder().token(TELEGRAM_TOKEN).build()

    # Register your handlers
    application.add_handler(CommandHandler("start", start))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    # Start the Bot
    print("Bot is running...")
    application.run_polling()

if __name__ == '__main__':
    main()