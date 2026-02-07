import psycopg2
from psycopg2.extras import RealDictCursor
import os
from datetime import datetime, timedelta


class Database:
    def __init__(self):
        self.connection = psycopg2.connect(
            dbname=os.getenv('DB_NAME'),
            user=os.getenv('DB_USER'),
            password=os.getenv('DB_PASSWORD'),
            host=os.getenv('DB_HOST'),
            port=os.getenv('DB_PORT')
        )
        self.cursor = self.connection.cursor(cursor_factory=RealDictCursor)

    def create_tables(self):
        """Создание таблиц в базе данных"""
        with open('create_tables.sql', 'r') as f:
            sql = f.read()
        self.cursor.execute(sql)
        self.connection.commit()

    def register_user(self, telegram_id, username, first_name, last_name):
        """Регистрация нового пользователя"""
        self.cursor.execute(
            """
            INSERT INTO users (telegram_id, username, first_name, last_name)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (telegram_id) DO NOTHING
            RETURNING id
            """,
            (telegram_id, username, first_name, last_name)
        )
        self.connection.commit()
        result = self.cursor.fetchone()
        return result['id'] if result else None

    def get_user(self, telegram_id):
        """Получение пользователя по telegram_id"""
        self.cursor.execute(
            "SELECT * FROM users WHERE telegram_id = %s",
            (telegram_id,)
        )
        return self.cursor.fetchone()

    def add_word(self, word, translation, example=None, difficulty_level=1):
        """Добавление нового слова в базу"""
        self.cursor.execute(
            """
            INSERT INTO english_words (word, translation, example, difficulty_level)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (word) DO NOTHING
            RETURNING id
            """,
            (word, translation, example, difficulty_level)
        )
        self.connection.commit()
        result = self.cursor.fetchone()
        return result['id'] if result else None

    def get_random_words(self, user_id, limit=5):
        """Получение случайных слов для изучения"""
        self.cursor.execute(
            """
            SELECT ew.* 
            FROM english_words ew
            WHERE ew.id NOT IN (
                SELECT word_id FROM user_progress WHERE user_id = %s AND learned = TRUE
            )
            ORDER BY RANDOM()
            LIMIT %s
            """,
            (user_id, limit)
        )
        return self.cursor.fetchall()

    def get_words_for_review(self, user_id):
        """Получение слов для повторения"""
        self.cursor.execute(
            """
            SELECT ew.*, up.correct_answers, up.wrong_answers
            FROM english_words ew
            JOIN user_progress up ON ew.id = up.word_id
            WHERE up.user_id = %s 
            AND up.learned = TRUE
            AND (up.next_review_date IS NULL OR up.next_review_date <= CURRENT_TIMESTAMP)
            ORDER BY up.next_review_date NULLS FIRST
            LIMIT 10
            """,
            (user_id,)
        )
        return self.cursor.fetchall()

    def update_progress(self, user_id, word_id, is_correct):
        """Обновление прогресса изучения слова"""
        # Получаем текущий прогресс
        self.cursor.execute(
            """
            SELECT * FROM user_progress 
            WHERE user_id = %s AND word_id = %s
            """,
            (user_id, word_id)
        )

        progress = self.cursor.fetchone()

        now = datetime.now()
        next_review = now + timedelta(days=1)  # Базовая логика интервальных повторений

        if progress:
            # Обновляем существующую запись
            correct = progress['correct_answers'] + (1 if is_correct else 0)
            wrong = progress['wrong_answers'] + (0 if is_correct else 1)

            # Определяем, выучено ли слово (если правильно отвечали 3 раза подряд)
            learned = correct >= 3

            self.cursor.execute(
                """
                UPDATE user_progress 
                SET correct_answers = %s,
                    wrong_answers = %s,
                    last_reviewed = %s,
                    next_review_date = %s,
                    learned = %s
                WHERE user_id = %s AND word_id = %s
                """,
                (correct, wrong, now, next_review, learned, user_id, word_id)
            )
        else:
            # Создаем новую запись
            self.cursor.execute(
                """
                INSERT INTO user_progress 
                (user_id, word_id, correct_answers, wrong_answers, last_reviewed, next_review_date, learned)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (user_id, word_id,
                 1 if is_correct else 0,
                 0 if is_correct else 1,
                 now, next_review,
                 False)
            )

        self.connection.commit()

    def get_user_stats(self, user_id):
        """Получение статистики пользователя"""
        self.cursor.execute(
            """
            SELECT 
                COUNT(DISTINCT word_id) as total_words,
                SUM(CASE WHEN learned = TRUE THEN 1 ELSE 0 END) as learned_words,
                SUM(correct_answers) as total_correct,
                SUM(wrong_answers) as total_wrong
            FROM user_progress 
            WHERE user_id = %s
            """,
            (user_id,)
        )
        return self.cursor.fetchone()

    def close(self):
        """Закрытие соединения с базой данных"""
        self.cursor.close()
        self.connection.close()