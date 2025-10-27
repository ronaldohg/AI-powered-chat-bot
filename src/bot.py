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

# Configure Gemini
genai.configure(api_key=GEMINI_API_KEY)

# Define your system instruction with character limit
system_instruction = """
You are a helpful and concise AI assistant in a Telegram chat. 
Your responses must NEVER exceed 4000 characters.
Be friendly but professional in your tone.
"""

# Initialize the model with system instruction
model = genai.GenerativeModel(
    model_name='gemini-2.5-flash',
    system_instruction=system_instruction
)

# Store chat sessions per user and token tracking
user_chats = {}
token_usage = {}  # To track cumulative token usage per user


def get_user_chat(user_id):
    """Get or create a chat session for a user"""
    if user_id not in user_chats:
        user_chats[user_id] = model.start_chat(history=[])
        token_usage[user_id] = {
            "prompt_tokens": 0, 
            "response_tokens": 0, 
            "total_tokens": 0,
            "history_tokens": 0  # Add this line
        }
    return user_chats[user_id]

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    # Start a fresh chat when user uses /start
    user_chats[user_id] = model.start_chat(history=[])
    token_usage[user_id] = {"prompt_tokens": 0, "response_tokens": 0, "total_tokens": 0}
    await update.message.reply_text(
        'Hello! I am a bot powered by Google Gemini. '
        'I will remember our conversation! Send me a message and I will try to answer intelligently!'
    )

async def clear(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Clear conversation history for this user"""
    user_id = update.effective_user.id
    user_chats[user_id] = model.start_chat(history=[])
    token_usage[user_id] = {"prompt_tokens": 0, "response_tokens": 0, "total_tokens": 0}
    await update.message.reply_text("Conversation history and token counter cleared! Starting fresh.")

async def tokens(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Show current token usage for this user"""
    user_id = update.effective_user.id
    if user_id in token_usage:
        stats = token_usage[user_id]
        await update.message.reply_text(
            f"📊 Token Usage Statistics:\n"
            f"• Prompt tokens: {stats['prompt_tokens']}\n"
            f"• Response tokens: {stats['response_tokens']}\n"
            f"• Total tokens: {stats['total_tokens']}\n"
            f"• Conversation turns: {len(user_chats[user_id].history)//2 if user_id in user_chats else 0}"
        )
    else:
        await update.message.reply_text("No token usage recorded yet. Send a message to start tracking!")

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    user_message = update.message.text
    
    # Get the user's specific chat session
    chat = get_user_chat(user_id)
    
    await update.message.chat.send_action(action="typing")
    
    try:
        # Count tokens for different components
        new_message_tokens = model.count_tokens(user_message)
        
        # Initialize history variables with default values
        history_text = ""
        history_tokens = type('Object', (), {'total_tokens': 0})()
        full_prompt_tokens = new_message_tokens
        
        # Count tokens for the entire chat history (without new message)
        if chat.history:
            # Convert history to format that can be counted
            history_text = ""
            for content in chat.history:
                # Extract text from each content part in history
                for part in content.parts:
                    history_text += part.text + " "
            history_text = history_text.strip()
            history_tokens = model.count_tokens(history_text) if history_text else type('Object', (), {'total_tokens': 0})()
        
        # Send message to Gemini with full history
        response = chat.send_message(user_message)
        
        # Count tokens for the response
        response_tokens = model.count_tokens(response.text)
        
        # Count tokens for the entire prompt (history + new message)
        if chat.history and history_text:
            full_prompt_text = history_text + " " + user_message
            full_prompt_tokens = model.count_tokens(full_prompt_text)
        else:
            full_prompt_tokens = new_message_tokens
        
        # Update token usage statistics
        token_usage[user_id]["prompt_tokens"] += full_prompt_tokens.total_tokens
        token_usage[user_id]["response_tokens"] += response_tokens.total_tokens
        token_usage[user_id]["total_tokens"] += (full_prompt_tokens.total_tokens + response_tokens.total_tokens)
        token_usage[user_id]["history_tokens"] = history_tokens.total_tokens  # Current history size
        
        # Send the response to user
        await update.message.reply_text(response.text)
        
        # Print detailed token information for debugging with history breakdown
        print(f"\n=== Token Usage Debug (with History Breakdown) ===")
        print(f"User ID: {user_id}")
        print(f"User message: '{user_message}'")
        print(f"New message tokens: {new_message_tokens.total_tokens}")
        print(f"Chat history tokens: {history_tokens.total_tokens}")
        print(f"Total prompt tokens (history + new): {full_prompt_tokens.total_tokens}")
        print(f"Response: '{response.text[:100]}{'...' if len(response.text) > 100 else ''}'")
        print(f"Response tokens: {response_tokens.total_tokens}")
        print(f"Total tokens this turn: {full_prompt_tokens.total_tokens + response_tokens.total_tokens}")
        print(f"Conversation history length: {len(chat.history)} messages")
        print(f"Cumulative totals - Prompt: {token_usage[user_id]['prompt_tokens']}, "
              f"Response: {token_usage[user_id]['response_tokens']}, "
              f"Total: {token_usage[user_id]['total_tokens']}")
        
        # Calculate efficiency metrics
        if full_prompt_tokens.total_tokens > 0:
            history_percentage = (history_tokens.total_tokens / full_prompt_tokens.total_tokens) * 100
            print(f"History represents {history_percentage:.1f}% of total prompt")
        
        print("=================================================\n")
        
    except Exception as e:
        print(f"An error occurred: {e}")
        await update.message.reply_text("Sorry, I encountered an error processing your request.")

def main() -> None:
    application = Application.builder().token(TELEGRAM_TOKEN).build()

    # Register handlers
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("clear", clear))
    application.add_handler(CommandHandler("tokens", tokens))  # New command to check tokens
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    print("Bot is running with memory and token tracking...")
    application.run_polling()

if __name__ == '__main__':
    main()