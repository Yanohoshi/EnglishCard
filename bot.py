import os
import logging
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage  # изменился путь
from aiogram.fsm.context import FSMContext  # изменился путь
from aiogram.fsm.state import State, StatesGroup  # изменился путь
from aiogram.filters import Command
from aiogram.types import Message
from aiogram import Router
from aiogram.enums import ParseMode
from aiogram.client.default import DefaultBotProperties
from dotenv import load_dotenv

from database import Database

# Загрузка переменных окружения
load_dotenv()

# Проверяем токен
TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
if not TOKEN:
    print("❌ ОШИБКА: Токен не найден в .env файле!")
    exit(1)

print(f"✅ Токен получен ({len(TOKEN)} символов)")

# Настройка логирования
logging.basicConfig(level=logging.INFO)

# Инициализация бота и диспетчера
bot = Bot(token=TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
storage = MemoryStorage()
dp = Dispatcher(storage=storage)  # ТОЛЬКО storage, без bot!

# Инициализация базы данных
db = Database()

# Создаем роутер
router = Router()
dp.include_router(router)


# Состояния для FSM
class LearningStates(StatesGroup):
    waiting_for_translation = State()
    waiting_for_word = State()
    waiting_for_translation_new = State()
    waiting_for_example = State()


# Команда /start
@router.message(Command("start"))
async def cmd_start(message: Message):
    # Регистрация пользователя
    user_id = db.register_user(
        message.from_user.id,
        message.from_user.username,
        message.from_user.first_name,
        message.from_user.last_name
    )

    if user_id:
        await message.answer(
            f"👋 Привет, {message.from_user.first_name}!\n\n"
            f"Добро пожаловать в бота для изучения английского языка!\n\n"
            f"Доступные команды:\n"
            f"/learn - начать изучение новых слов\n"
            f"/review - повторить выученные слова\n"
            f"/add_word - добавить новое слово\n"
            f"/stats - моя статистика\n"
            f"/help - справка"
        )
    else:
        await message.answer("С возвращением! Рад снова вас видеть!")


# Команда /learn - изучение новых слов
@router.message(Command("learn"))
async def cmd_learn(message: Message, state: FSMContext):
    user = db.get_user(message.from_user.id)
    if not user:
        await message.answer("Сначала зарегистрируйтесь с помощью /start")
        return

    words = db.get_random_words(user['id'], limit=3)

    if not words:
        await message.answer("🎉 Поздравляем! Вы выучили все доступные слова!")
        await message.answer("Вы можете добавить новые слова с помощью /add_word")
        return

    # Сохраняем слова в состояние для проверки
    await state.update_data(words_to_learn=words, current_word_index=0)

    # Показываем первое слово
    await show_next_word(message, state)


async def show_next_word(message: Message, state: FSMContext):
    data = await state.get_data()
    words = data.get('words_to_learn', [])
    current_index = data.get('current_word_index', 0)

    if current_index >= len(words):
        await message.answer("🎉 Отлично! Вы завершили сессию изучения!")
        await state.clear()
        return

    word = words[current_index]
    await state.update_data(current_word=word)

    await message.answer(
        f"📖 Слово: <b>{word['word']}</b>\n\n"
        f"Пример использования:\n"
        f"<i>{word['example'] or 'Нет примера'}</i>\n\n"
        f"Введите перевод этого слова:"
    )

    await state.set_state(LearningStates.waiting_for_translation)


@router.message(LearningStates.waiting_for_translation)
async def check_translation(message: Message, state: FSMContext):
    user_translation = message.text.strip().lower()
    data = await state.get_data()
    word = data.get('current_word', {})
    current_index = data.get('current_word_index', 0)
    words = data.get('words_to_learn', [])

    correct_translation = word['translation'].lower()
    is_correct = user_translation == correct_translation

    # Получаем пользователя из БД
    user = db.get_user(message.from_user.id)

    # Обновляем прогресс
    if user:
        db.update_progress(user['id'], word['id'], is_correct)

    if is_correct:
        await message.answer(f"✅ Верно! Перевод: {word['translation']}")
    else:
        await message.answer(f"❌ Неверно. Правильный перевод: {word['translation']}")

    # Переходим к следующему слову
    await state.update_data(current_word_index=current_index + 1)

    # Показываем следующее слово
    await show_next_word(message, state)


# Команда /add_word - добавление нового слова
@router.message(Command("add_word"))
async def cmd_add_word(message: Message, state: FSMContext):
    await message.answer("Введите английское слово, которое хотите добавить:")
    await state.set_state(LearningStates.waiting_for_word)


@router.message(LearningStates.waiting_for_word)
async def process_word(message: Message, state: FSMContext):
    await state.update_data(word=message.text.strip())
    await message.answer("Теперь введите перевод этого слова:")
    await state.set_state(LearningStates.waiting_for_translation_new)


@router.message(LearningStates.waiting_for_translation_new)
async def process_translation(message: Message, state: FSMContext):
    await state.update_data(translation=message.text.strip())
    await message.answer(
        "Хотите добавить пример использования? (Отправьте пример или 'пропустить' чтобы пропустить)"
    )
    await state.set_state(LearningStates.waiting_for_example)


@router.message(LearningStates.waiting_for_example)
async def process_example(message: Message, state: FSMContext):
    data = await state.get_data()
    word = data['word']
    translation = data['translation']
    example = None if message.text.lower() == 'пропустить' else message.text

    # Добавляем слово в базу данных
    word_id = db.add_word(word, translation, example)

    if word_id:
        await message.answer(
            f"✅ Слово успешно добавлено!\n\n"
            f"<b>{word}</b> - {translation}\n"
            f"Пример: {example or 'Не указан'}"
        )
    else:
        await message.answer("Это слово уже существует в базе данных!")

    await state.clear()


# Команда /stats - статистика
@router.message(Command("stats"))
async def cmd_stats(message: Message):
    user = db.get_user(message.from_user.id)
    if not user:
        await message.answer("Сначала зарегистрируйтесь с помощью /start")
        return

    stats = db.get_user_stats(user['id'])

    if stats and stats['total_words'] > 0:
        accuracy = (stats['total_correct'] /
                    (stats['total_correct'] + stats['total_wrong'])) * 100

        await message.answer(
            f"📊 Ваша статистика:\n\n"
            f"Всего изучено слов: {stats['learned_words'] or 0}\n"
            f"Всего слов в процессе: {stats['total_words'] or 0}\n"
            f"Правильных ответов: {stats['total_correct'] or 0}\n"
            f"Ошибок: {stats['total_wrong'] or 0}\n"
            f"Точность: {accuracy:.1f}%"
        )
    else:
        await message.answer("Вы еще не начали изучать слова! Используйте /learn")


# Команда /help - справка
@router.message(Command("help"))
async def cmd_help(message: Message):
    await message.answer(
        "📚 <b>Обучалка английскому языку</b>\n\n"
        "Доступные команды:\n"
        "/start - начать работу с ботом\n"
        "/learn - изучить новые слова\n"
        "/review - повторить выученные слова\n"
        "/add_word - добавить свое слово\n"
        "/stats - моя статистика\n"
        "/help - эта справка\n\n"
        "💡 <b>Как это работает:</b>\n"
        "1. Бот показывает английское слово\n"
        "2. Вы вводите перевод\n"
        "3. Бот проверяет и показывает результат\n"
        "4. Слова повторяются по алгоритму интервальных повторений"
    )


# Запуск бота
async def main():
    # Создание таблиц при первом запуске
    db.create_tables()

    # Запуск бота
    print("🤖 Бот запущен...")
    await dp.start_polling(bot)


if __name__ == '__main__':
    import asyncio

    asyncio.run(main())