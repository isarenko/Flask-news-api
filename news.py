import requests
from bs4 import BeautifulSoup
from flask import Flask, jsonify, render_template, request, session
from werkzeug.security import generate_password_hash, check_password_hash
import time
from datetime import datetime
from flask_sqlalchemy import SQLAlchemy
import uuid 

app = Flask(__name__)
app.secret_key = 'secretkey'

# Настройка SQLAlchemy
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///app.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
db = SQLAlchemy(app)

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password_hash = db.Column(db.String(128), nullable=False)

class ArticleActivity(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), db.ForeignKey('user.username'), nullable=True)
    device_id = db.Column(db.String(128), nullable=True)  # Для неавторизованных пользователей
    article_id = db.Column(db.String, nullable=False)
    likes = db.Column(db.Integer, default=0)
    dislikes = db.Column(db.Integer, default=0)

# Создание всех таблиц
with app.app_context():
    db.create_all()

CACHE_TTL = 300
cache = {
    'news': [],
    'timestamp': None
}

def fetch_news(limit=250):
    current_time = time.time()

    # Проверяем кэш
    if cache['timestamp'] is not None and (current_time - cache['timestamp']) < CACHE_TTL:
        return cache['news']

    news = []
    start_page = 1

    while len(news) < limit:
        url = f'https://news.tyuiu.ru/sections/novosti-tiu?page={start_page}'
        response = requests.get(url)

        if response.status_code != 200:
            break

        soup = BeautifulSoup(response.text, 'html.parser')
        articles = []

        for item in soup.select("a.space-y-5"):
            title = item.select_one(".title").text.strip()
            link = item['href']
            image = item.select_one("img")['src'] if item.select_one("img") else None
            
            if image and not image.startswith('http'):
                image = url + image

            date_element = item.find_all("p")[-1]
            date = date_element.text.strip() if date_element else None
            date = datetime.strptime(date, '%d.%m.%Y') if date else datetime.min
            formatted_date = date.strftime('%d.%m.%Y')  # Новый формат даты

            view_count_element = item.select_one("p.flex.items-center.gap-1 span")
            views = int(view_count_element.text.strip()) if view_count_element else 0

            activity = ArticleActivity.query.filter_by(article_id=link).first()
            likes = activity.likes if activity else 0
            dislikes = activity.dislikes if activity else 0

            articles.append({
                "id": link,
                "title": title,
                "summary": fetch_summary(link),
                "image": image,
                "date": formatted_date,
                "link": link,
                "views": views,
                "likes": likes,
                "dislikes": dislikes,
                "raw_date": date
            })

            if len(articles) >= limit - len(news):  # Если накапливаем необходимое количество статей
                break  # Остановка, если достигли цели

        if not articles:  # Если на странице больше нет статей, выходим из цикла
            break

        news.extend(articles)  # Переносим собранные статьи в общий список
        start_page += 1  # Переходим к следующей странице

    cache['news'] = news[:limit]  # Кэширование до лимита
    cache['timestamp'] = current_time
    return cache['news']


def fetch_summary(link):
    response = requests.get(link)
    if response.status_code != 200:
        return ""
    soup = BeautifulSoup(response.text, 'html.parser')
    paragraphs = soup.select("#content .paragraph-text")
    return ' '.join([para.text.replace('\n', ' ').strip() for para in paragraphs[:1]]).strip()

@app.route('/news', methods=['GET'])
def display_news():
    news_articles = fetch_news(limit=20) 
    return render_template('index.html', articles=news_articles)

@app.route('/allnews', methods=['GET'])
def display_all_news():
    news_articles = fetch_news(limit=250)  
    return render_template('allnews.html', articles=news_articles)

@app.route('/api/allnews', methods=['GET'])
def get_allnews():
    sort_by = request.args.get('sort_by', default='date')  # Получаем параметр сортировки
    news = fetch_news(limit=250)

    # Сортировка новостей в зависимости от параметра
    if sort_by == 'likes':
        news.sort(key=lambda x: x['likes'], reverse=True)
    elif sort_by == 'dislikes':
        news.sort(key=lambda x: x['dislikes'], reverse=True)
    elif sort_by == 'views':
        news.sort(key=lambda x: x['views'], reverse=True)
    else:
        # Сортировка по raw_date
        news.sort(key=lambda x: x['raw_date'], reverse=True)

    return jsonify(news)

@app.route('/api/news', methods=['GET'])
def get_news():
    sort_by = request.args.get('sort_by', default='date')  # Получаем параметр сортировки
    news = fetch_news(limit=20)

    # Сортировка новостей в зависимости от параметра
    if sort_by == 'likes':
        news.sort(key=lambda x: x['likes'], reverse=True)
    elif sort_by == 'dislikes':
        news.sort(key=lambda x: x['dislikes'], reverse=True)
    elif sort_by == 'views':
        news.sort(key=lambda x: x['views'], reverse=True)
    else:
        # Сортировка по raw_date
        news.sort(key=lambda x: x['raw_date'], reverse=True)

    return jsonify(news)

@app.route('/api/register', methods=['POST'])
def register():
    username = request.json.get('username')
    password = request.json.get('password')

    if User.query.filter_by(username=username).first():
        return jsonify({'message': 'Пользователь уже существует.'}), 400

    new_user = User(username=username, password_hash=generate_password_hash(password))
    db.session.add(new_user)
    db.session.commit()

    return jsonify({'message': 'Регистрация успешна!'})

@app.route('/api/login', methods=['POST'])
def login():
    username = request.json.get('username')
    password = request.json.get('password')

    user = User.query.filter_by(username=username).first()
    if user is None or not check_password_hash(user.password_hash, password):
        return jsonify({'message': 'Неверные имя пользователя или пароль.'}), 403

    session['username'] = username
    return jsonify({'message': 'Успешный вход!'})

@app.route('/api/article/action', methods=['POST'])
def article_action():
    data = request.json
    article_id = data.get('article_id')
    action = data.get('action')
    device_id = request.cookies.get('device_id')

    if action not in ['like', 'dislike']:
        return jsonify({'error': 'Invalid action'}), 400

    if 'username' not in session and not device_id:
        return jsonify({'error': 'Not authenticated'}), 401

    existing_activity = ArticleActivity.query.filter(
        ((ArticleActivity.username == session.get('username')) & (ArticleActivity.device_id.is_(None))) |
        ((ArticleActivity.device_id == device_id) & (ArticleActivity.username.is_(None))),
        ArticleActivity.article_id == article_id).first()

    if existing_activity:
        # Обновляем количествo лайков или дизлайков
        if action == 'like':
            existing_activity.likes += 1
        elif action == 'dislike':
            existing_activity.dislikes += 1
        db.session.commit()
        return jsonify({'likes': existing_activity.likes, 'dislikes': existing_activity.dislikes})

    # Если это новая активность
    new_activity = ArticleActivity(
        username=session.get('username'),
        device_id=device_id,  # Используем device_id, если пользователь не вошел в систему
        article_id=article_id,
        likes=1 if action == 'like' else 0,
        dislikes=1 if action == 'dislike' else 0,
    )

    db.session.add(new_activity)
    db.session.commit()

    return jsonify({'likes': new_activity.likes, 'dislikes': new_activity.dislikes})


@app.route('/api/report', methods=['GET'])
def report_data():
    if 'username' not in session:
        return jsonify({'message': 'Необходима авторизация!'}), 403

    activities = ArticleActivity.query.all()  
    report = {}
    titles = {article['id']: article['title'] for article in fetch_news(250)}  # Получаем заголовки статей

    for activity in activities:
        # Если статья не в репорте, добавляем её с начальным значением лайков и дизлайков
        if activity.article_id not in report:
            report[activity.article_id] = {
                'likes': activity.likes,
                'dislikes': activity.dislikes,
                'title': titles.get(activity.article_id, "Неизвестно")
            }
        else:
            report[activity.article_id]['likes'] += activity.likes
            report[activity.article_id]['dislikes'] += activity.dislikes

    # Приводим к списку для возвращения в JSON формате
    report_list = [{'title': report[article_id]['title'], 'likes': report[article_id]['likes'], 'dislikes': report[article_id]['dislikes']} for article_id in report]

    return jsonify(report_list)

@app.route('/api/logout', methods=['POST'])
def logout():
    session.pop('username', None)
    return jsonify({'message': 'Вы вышли из системы!'})

@app.route('/report', methods=['GET'])
def report():
    if 'username' not in session:
        return jsonify({'message': 'Необходима авторизация!'}), 403

    report_data = {}  # Prepare to hold our report
    activities = ArticleActivity.query.all()

    for activity in activities:
        if activity.article_id not in report_data:
            report_data[activity.article_id] = {'likes': 0, 'dislikes': 0}
        report_data[activity.article_id]['likes'] += activity.likes
        report_data[activity.article_id]['dislikes'] += activity.dislikes

    return render_template('report.html', report_data=report_data)

@app.route('/clear_db', methods=['POST'])
def clear_db():
    db.session.query(User).delete()
    db.session.query(ArticleActivity).delete()
    db.session.commit()
    return jsonify({'message': 'База данных очищена!'})
if __name__ == '__main__':
    app.run(debug=True)








