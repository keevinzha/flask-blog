# -*- coding: utf-8 -*-
"""
@Time ： 2026/5/3 23:48
@Auth ： keevinzha
@File ：migrate_data.py.py
@IDE ：PyCharm
"""
import os
from dotenv import load_dotenv
from sqlalchemy.engine import make_url

load_dotenv()

import pymysql
from slugify import slugify
from app import create_app, db
from app.models import Article, Category

app = create_app('default')

# 连接旧数据库
db_url = make_url(os.environ["DATABASE_URL"])
old_db = pymysql.connect(
    host='127.0.0.1',
    user=db_url.username,
    password=db_url.password,
    database='blog',
    charset='utf8mb4'
)

with app.app_context():
    cursor = old_db.cursor(pymysql.cursors.DictCursor)

    # 迁移分类
    cursor.execute("SELECT * FROM article_category WHERE active=1")
    old_categories = cursor.fetchall()

    cat_map = {}  # 旧id -> 新Category对象
    for old_cat in old_categories:
        cat = Category.query.filter_by(name=old_cat['name']).first()
        if not cat:
            cat = Category(
                name=old_cat['name'],
                slug=old_cat['name_url']
            )
            db.session.add(cat)
            db.session.flush()
        cat_map[old_cat['id']] = cat

    # 迁移文章
    cursor.execute("SELECT * FROM article_article WHERE is_open=1 ORDER BY add_time")
    old_articles = cursor.fetchall()

    for old in old_articles:
        slug = old['article_url'].replace('_', '-')
        if Article.query.filter_by(slug=slug).first():
            print(f"跳过已存在: {slug}")
            continue

        article = Article(
            title=old['title'],
            slug=slug,
            summary=old['desc'],
            content=old['content'],
            view_count=old['click_count'],
            is_published=bool(old['is_open']),
            is_recommended=bool(old['is_recommend']),
            category_id=cat_map[old['category_id']].id if old['category_id'] and old[
                'category_id'] in cat_map else None,
            created_at=old['add_time'],
            updated_at=old['update_time'],
        )
        db.session.add(article)
        print(f"迁移: {old['title']}")

    db.session.commit()
    print("迁移完成")

old_db.close()
