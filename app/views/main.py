# -*- coding: utf-8 -*-
"""
@Time ： 2026/5/3 16:05
@Auth ： keevinzha
@File ：main.py
@IDE ：PyCharm
"""
from flask import Blueprint, render_template, jsonify, url_for, request, Response
from app.models import Article
from app.models.deep_work import build_weeks_json
from app import db
from app.catalog import indexes, public, shelf, TOOLS
from xml.sax.saxutils import escape
from app.models.about import Project
from app.models.article_activity import ArticleActivity
from datetime import timedelta, date
import json

main = Blueprint('main', __name__)


@main.route('/search-data.json')
def search_data():
    posts = public().all()
    data = [
        {
            'title': p.title,
            'href': url_for('blog.article_detail', slug=p.slug),
            'content': p.summary or '',
            'section': p.category.name if p.category else '',
        }
        for p in posts
    ]
    return jsonify(data)


@main.route('/about')
def about():
    books=shelf().all()
    read_books=shelf('read').all()
    projects=Project.query.filter_by(is_active=True).all()

    one_year_ago = date.today() - timedelta(days=365)
    activities = db.session.query(
        ArticleActivity.date,
        db.func.sum(ArticleActivity.edit_count)
    ).join(Article, Article.id == ArticleActivity.article_id)\
     .filter(
         Article.is_published == True,
         ArticleActivity.date >= one_year_ago,
         ArticleActivity.edit_count > 0
     ).group_by(ArticleActivity.date).all()

    heatmap_data = {str(d): int(cnt) for d, cnt in activities}

    return render_template('about.html',
                           books=books,
                           read_books=read_books,
                           projects=projects,
                           active='about',
                           heatmap_data=heatmap_data)


@main.route('/magpie-murders')
def magpie_murders():
    return render_template('magpie_murders.html')



@main.route('/sitemap.xml')
def sitemap():
    base = request.host_url.rstrip('/')

    urls = []

    # 静态页面
    static_pages = [
        ('/', '1.0', 'daily'),
        ('/blog/', '0.9', 'daily'),
        ('/about', '0.8', 'monthly'),
        ('/books', '0.7', 'monthly'),
    ]
    static_pages.extend((path,'0.8','weekly') for path in
        ['/tech','/invest','/reading','/archive','/playground']+
        [tool['path'] for tool in TOOLS]+
        [f'/books/{b.id}' for b in shelf('all')])
    for path, priority, changefreq in static_pages:
        urls.append({
            'loc': base + path,
            'priority': priority,
            'changefreq': changefreq,
            'lastmod': None,
        })

    # 已发布文章
    articles = public().order_by(Article.updated_at.desc()).all()
    for article in articles:
        urls.append({
            'loc': base + url_for('blog.article_detail', slug=article.slug),
            'priority': '0.8',
            'changefreq': 'weekly',
            'lastmod': article.updated_at.strftime('%Y-%m-%d') if article.updated_at else None,
        })

    # 分类页面
    categories,tags,all_series=indexes()
    for cat in categories:
        urls.append({
            'loc': base + url_for('blog.category', slug=cat.slug),
            'priority': '0.6',
            'changefreq': 'weekly',
            'lastmod': None,
        })

    # 标签页面

    for tag in tags:
        urls.append({
            'loc': base + url_for('blog.tag', slug=tag.slug),
            'priority': '0.5',
            'changefreq': 'weekly',
            'lastmod': None,
        })

    # 系列页面

    for s in all_series:
        urls.append({
            'loc': base + url_for('blog.series', slug=s.slug),
            'priority': '0.7',
            'changefreq': 'weekly',
            'lastmod': s.created_at.strftime('%Y-%m-%d') if s.created_at else None,
        })

    xml_lines = ['<?xml version="1.0" encoding="UTF-8"?>',
                 '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u in urls:
        xml_lines.append('  <url>')
        xml_lines.append(f'    <loc>{escape(u["loc"])}</loc>')
        if u['lastmod']:
            xml_lines.append(f'    <lastmod>{u["lastmod"]}</lastmod>')
        xml_lines.append(f'    <changefreq>{u["changefreq"]}</changefreq>')
        xml_lines.append(f'    <priority>{u["priority"]}</priority>')
        xml_lines.append('  </url>')
    xml_lines.append('</urlset>')

    return Response('\n'.join(xml_lines), mimetype='application/xml')


@main.route('/deep-work')
def deep_work():
    today = date.today()
    weeks = build_weeks_json(year=today.year, num_weeks=None)
    return render_template('deep_work_table.html',
                           weeks_json=json.dumps(weeks),active='playground',
                           related=public().filter_by(slug=next((t['related'] for t in TOOLS if t['path']=='/deep-work'),None)).first(),
                           now=today)


@main.route('/robots.txt')
def robots():
    base = request.host_url.rstrip('/')
    content = f"""User-agent: *
Allow: /
Disallow: /admin/

Sitemap: {base}/sitemap.xml
"""
    return Response(content, mimetype='text/plain')
