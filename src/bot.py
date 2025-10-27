import logging
import os
import sys
import google.generativeai as genai
from telegram import Update, ReplyKeyboardMarkup, ReplyKeyboardRemove
from telegram.ext import Application, CommandHandler, MessageHandler, filters, ContextTypes, ConversationHandler
from dotenv import load_dotenv
from datetime import datetime, date
import json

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

TELEGRAM_TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY')

# Configure Gemini
genai.configure(api_key=GEMINI_API_KEY)

# System instruction with character limit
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
token_usage = {}
daily_limits = {}
user_last_reset = {}

# Daily token limit per user
DAILY_TOKEN_LIMIT = 10000

# History tokens warning
HISTORY_WARNING = 1000

# Menu buttons
MAIN_MENU_BUTTONS = [
    ["🧮 Remaining Tokens"],
    ["🗑️ Clear History", "ℹ️ Bot Info"]
]

def get_user_chat(user_id):
    """Get or create a chat session for a user"""
    if user_id not in user_chats:
        user_chats[user_id] = model.start_chat(history=[])
        token_usage[user_id] = {
            "prompt_tokens": 0, 
            "response_tokens": 0, 
            "total_tokens": 0,
            "history_tokens": 0,
            "daily_tokens": 0,
            "last_reset": datetime.now().date().isoformat()
        }
    return user_chats[user_id]

def get_daily_tokens_remaining(user_id):
    """Calculate remaining daily tokens for a user"""
    if user_id not in token_usage:
        return DAILY_TOKEN_LIMIT
    
    # Check if we need to reset daily tokens (new day)
    today = datetime.now().date().isoformat()
    if token_usage[user_id]["last_reset"] != today:
        token_usage[user_id]["daily_tokens"] = 0
        token_usage[user_id]["last_reset"] = today
    
    used_tokens = token_usage[user_id]["daily_tokens"]
    remaining = DAILY_TOKEN_LIMIT - used_tokens
    return max(0, remaining)

def update_daily_tokens(user_id, tokens_used):
    """Update daily token usage for a user"""
    if user_id not in token_usage:
        get_user_chat(user_id)  # Initialize if not exists
    
    # Reset if new day
    today = datetime.now().date().isoformat()
    if token_usage[user_id]["last_reset"] != today:
        token_usage[user_id]["daily_tokens"] = 0
        token_usage[user_id]["last_reset"] = today
    
    token_usage[user_id]["daily_tokens"] += tokens_used

def create_main_menu():
    """Create the main menu keyboard"""
    return ReplyKeyboardMarkup(MAIN_MENU_BUTTONS, resize_keyboard=True, input_field_placeholder="Choose an option...")

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    # Start a fresh chat when user uses /start
    user_chats[user_id] = model.start_chat(history=[])
    token_usage[user_id] = {
        "prompt_tokens": 0, 
        "response_tokens": 0, 
        "total_tokens": 0,
        "history_tokens": 0,
        "daily_tokens": 0,
        "last_reset": datetime.now().date().isoformat()
    }
    
    welcome_text = (
        "🤖 Welcome to AI Assistant!\n\n"
        f"• You have {DAILY_TOKEN_LIMIT:,} tokens daily\n"
        "• Use the menu below to interact\n"
        "• Select '💬 Chat with AI' to start chatting\n\n"
        "Your tokens reset every day at midnight UTC."
    )
    
    await update.message.reply_text(
        welcome_text,
        reply_markup=create_main_menu()
    )

async def handle_menu_selection(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle menu button selections"""
    user_id = update.effective_user.id
    text = update.message.text
    
    if text == "🧮 Remaining Tokens":
        remaining = get_daily_tokens_remaining(user_id)
        used = token_usage.get(user_id, {}).get("daily_tokens", 0)
        
        progress_bar = create_progress_bar(used, DAILY_TOKEN_LIMIT)
        
        message = (
            f"📊 Token Usage Today\n\n"
            f"• Used: {used:,} tokens\n"
            f"• Remaining: {remaining:,} tokens\n"
            f"• Daily limit: {DAILY_TOKEN_LIMIT:,} tokens\n\n"
            f"{progress_bar}\n\n"
        )
        
        if remaining < 1000:
            message += "⚠️ Low token warning! Use them wisely."
        
        await update.message.reply_text(message, reply_markup=create_main_menu())
        
    elif text == "🗑️ Clear History":
        if user_id in user_chats:
            user_chats[user_id] = model.start_chat(history=[])
            token_usage[user_id]["history_tokens"] = 0
            await update.message.reply_text(
                "✅ Chat history cleared! Starting fresh conversation.",
                reply_markup=create_main_menu()
            )
        else:
            await update.message.reply_text(
                "No active chat history to clear.",
                reply_markup=create_main_menu()
            )
            
    elif text == "ℹ️ Bot Info":
        info_text = (
            "🤖 AI Assistant Bot Info\n\n"
            "• Powered by Google Gemini AI\n"
            "• Daily token limit: 10,000 per user\n"
            "• Responses limited to 4,000 characters\n"
            "• Chat history is maintained per user\n"
            "• Tokens reset daily at midnight UTC\n\n"
            "Use the menu buttons to interact with me!"
        )
        await update.message.reply_text(info_text, reply_markup=create_main_menu())
        
    

def create_progress_bar(used, total):
    """Create a visual progress bar for token usage"""
    percentage = min(100, int((used / total) * 100))
    filled = int(percentage / 10)
    empty = 10 - filled
    bar = "🔵" * filled + "⚪" * empty
    return f"{bar} {percentage}%"

def enforce_character_limit(text, max_length=4000):
    """Enforce character limit while trying to end at a sentence boundary"""
    if len(text) <= max_length:
        return text
    
    # Try to truncate at the last sentence end before the limit
    truncated = text[:max_length-3]  # Reserve space for "..."
    
    # Find the last sentence end
    last_period = truncated.rfind('. ')
    last_question = truncated.rfind('? ')
    last_exclamation = truncated.rfind('! ')
    
    sentence_end = max(last_period, last_question, last_exclamation)
    
    if sentence_end > max_length * 0.7:  # Only if we found a reasonable break point
        return text[:sentence_end+1] + ".."
    else:
        return truncated + "..."

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user_id = update.effective_user.id
    user_message = update.message.text
    
    # Skip if this is a menu command (handled separately)
    if user_message in ["🧮 Remaining Tokens", "🗑️ Clear History", "ℹ️ Bot Info", "💬 Chat with AI"]:
        return
    
    # Check daily token limit
    remaining_tokens = get_daily_tokens_remaining(user_id)
    if remaining_tokens <= 0:
        await update.message.reply_text(
            "❌ Daily token limit exceeded!\n\n"
            f"You've used all {DAILY_TOKEN_LIMIT:,} tokens for today. "
            "Please try again tomorrow.\n\n"
            "Use the menu to check your token usage.",
            reply_markup=create_main_menu()
        )
        return
    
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
        
        # Calculate total tokens used in this interaction
        total_tokens_this_turn = full_prompt_tokens.total_tokens + response_tokens.total_tokens
        
        # Check if this would exceed daily limit
        if total_tokens_this_turn > remaining_tokens:
            await update.message.reply_text(
                f"❌ This message would exceed your daily token limit!\n\n"
                f"Remaining tokens: {remaining_tokens:,}\n"
                f"Estimated tokens needed: {total_tokens_this_turn:,}\n\n"
                "Please try a shorter message or wait until tomorrow.",
                reply_markup=create_main_menu()
            )
            return
        
        # Update token usage statistics
        token_usage[user_id]["prompt_tokens"] += full_prompt_tokens.total_tokens
        token_usage[user_id]["response_tokens"] += response_tokens.total_tokens
        token_usage[user_id]["total_tokens"] += total_tokens_this_turn
        token_usage[user_id]["history_tokens"] = history_tokens.total_tokens
        update_daily_tokens(user_id, total_tokens_this_turn)
        
        # Prepare the response with optional history warning
        final_response = enforce_character_limit(response.text)
        
        # Add history warning if history tokens > 2000
        if history_tokens.total_tokens > HISTORY_WARNING:
            history_warning = (
                f"\n\n⚠️ *Token Notice:* Your conversation history is using "
                f"{history_tokens.total_tokens:,} tokens. "
                f"Consider using 'Clear History' to free up tokens."
            )
            # Make sure we don't exceed character limit with the warning
            if len(final_response) + len(history_warning) <= 4000:
                final_response += history_warning
            else:
                # If adding warning would exceed limit, truncate main response
                available_space = 4000 - len(history_warning) - 3
                final_response = final_response[:available_space] + "..." + history_warning
        
        # Send the response to user
        await update.message.reply_text(final_response, reply_markup=create_main_menu())
        
        # Print detailed token information for debugging
        remaining_after = get_daily_tokens_remaining(user_id)
        print(f"\n=== Token Usage Debug ===")
        print(f"User ID: {user_id}")
        print(f"User message: '{user_message}'")
        print(f"New message tokens: {new_message_tokens.total_tokens}")
        print(f"Chat history tokens: {history_tokens.total_tokens}")
        print(f"Total prompt tokens (history + new): {full_prompt_tokens.total_tokens}")
        print(f"Response tokens: {response_tokens.total_tokens}")
        print(f"Total tokens this turn: {total_tokens_this_turn}")
        print(f"Daily tokens used: {token_usage[user_id]['daily_tokens']:,}/{DAILY_TOKEN_LIMIT:,}")
        print(f"Remaining daily tokens: {remaining_after:,}")
        print(f"Conversation history length: {len(chat.history)} messages")
        
        # Warn if response was close to limit
        if len(final_response) > 3500:
            print(f"⚠️ Long response warning: {len(final_response)}/4000 characters")
            
        print("========================\n")
        
    except Exception as e:
        print(f"An error occurred: {e}")
        await update.message.reply_text(
            "Sorry, I encountered an error processing your request.",
            reply_markup=create_main_menu()
        )

def main() -> None:
    application = Application.builder().token(TELEGRAM_TOKEN).build()

    # Register handlers
    application.add_handler(CommandHandler("start", start))
    application.add_handler(MessageHandler(filters.Text(["🧮 Remaining Tokens", "🗑️ Clear History", "ℹ️ Bot Info", "💬 Chat with AI"]), handle_menu_selection))
    application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    print("Bot is running with menu buttons and token management...")
    application.run_polling()

if __name__ == '__main__':
    main()