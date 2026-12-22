# ruff: noqa: T201
"""Call Odoo from an external program: the standard JSON-2 API and our own endpoints.

Create a key in Odoo: your avatar -> My Preferences -> Security -> API Keys.
Pass it in the environment, never write it in the code or commit it to git::

    export ODOO_URL=http://localhost:8069 ODOO_DB=my_database
    read -rs ODOO_API_KEY && export ODOO_API_KEY
    python json2_client.py
"""
import os

import requests

URL = os.environ.get('ODOO_URL', 'http://localhost:8069').rstrip('/')
# Без timeout програма чекатиме на недоступний сервер вічно
TIMEOUT = 30


def main():
    session = requests.Session()
    session.headers['Authorization'] = f"Bearer {os.environ['ODOO_API_KEY']}"
    # Потрібен, коли на сервері кілька баз
    if database := os.environ.get('ODOO_DB'):
        session.headers['X-Odoo-Database'] = database

    # 1. Стандартний API: /json/2/<модель>/<метод>. Працює для будь-якої
    # моделі без коду в модулі, аргументи методу - ключі JSON
    response = session.post(f'{URL}/json/2/odoo.school.library.book/search_read', timeout=TIMEOUT, json={
        'domain': [['inventory_state', '=', 'available']],
        'fields': ['name', 'isbn'],
        'limit': 5,
    })
    # raise_for_status: 401, 403, 422 стануть винятком, не "порожньою" відповіддю
    response.raise_for_status()
    for book in response.json():
        print('JSON-2:', book['id'], book['name'])

    # 2. Наш API: формат відповіді визначили ми, не поля моделі
    response = session.get(f'{URL}/library/api/v1/books', params={'limit': 5}, timeout=TIMEOUT)
    response.raise_for_status()
    body = response.json()
    print('Total:', body['total'])
    for book in body['items']:
        print('Own API:', book['id'], book['name'], book['author'])


if __name__ == '__main__':
    main()
