# Додаткові уроки: сайт, імпорт файлів, API

Приклади до курсу під Odoo 19. Кожен модуль доповнює бібліотеку з уроку 6.6
(`section-06/school_lessonn_6_6/odoo_school_library`), тож спершу варто пройти блоки 3–6.
Коментарі в коді пояснюють, **навіщо** зроблено саме так.

| Тема | Модуль | Що подивитись |
|---|---|---|
| Форма на сайті | [odoo_school_library_request](odoo_school_library_request) | `controllers/main.py` — прийом і перевірка форми, файл, CSRF; `data/website_form_data.xml` — та сама модель у конструкторі форм |
| Сторінка з модуля | [odoo_school_library_page](odoo_school_library_page) | `data/website_page_data.xml` — статична `/library`; `controllers/main.py` — каталог `/library/books` з пошуком |
| Свій блок сайту | [odoo_school_library_snippet](odoo_school_library_snippet) | `views/snippets/` — шаблон блоку та його реєстрація в редакторі |
| Імпорт файлів | [odoo_school_library_import](odoo_school_library_import) | `wizards/odoo_school_library_book_import.py` — читання xlsx/csv, перевірка рядків, транзакції |
| API | [odoo_school_library_api](odoo_school_library_api) | `controllers/main.py` — свої JSON-адреси; `examples/json2_client.py` — виклик Odoo ззовні |

## Як запустити

З кореня цього репозиторію (шляхи до Odoo замініть на свої). Вкажіть лише ті модулі, які потрібні:

```bash
odoo-bin -d library_additional \
  --addons-path=<odoo>/addons,<odoo>/odoo/addons,section-06/school_lessonn_6_6,additional \
  -i odoo_school_library_import,odoo_school_library_api
```

Тести одного модуля:

```bash
odoo-bin -d library_additional_test \
  --addons-path=<odoo>/addons,<odoo>/odoo/addons,section-06/school_lessonn_6_6,additional \
  -i odoo_school_library_import --test-tags /odoo_school_library_import --stop-after-init
```

## Імпорт файлів

Меню **Library → Catalog → Import Books**. Для проби є `odoo_school_library_import/examples/books.csv`:
у ньому навмисно зіпсовано два рядки — дата `someday` і повтор ISBN. Завантажте його в кожному режимі:

| Режим | Що стається з базою |
|---|---|
| Check Only | усе записується всередині `savepoint` і відкочується — видно й ті помилки, які знаходить лише база |
| All or Nothing | одна помилка — не записано нічого |
| Save Valid Rows | свій `savepoint` на кожен рядок: правильні збережено, решта у звіті з номерами |

Головне: увесь HTTP-запит — одна транзакція. Odoo робить `COMMIT`, коли метод завершився, і `ROLLBACK`,
якщо він впав. Тому `self.env.cr.commit()` у візарді не потрібен: він зафіксував би половину файлу.

## API

Є два шляхи:

1. **Стандартний JSON-2** — `POST /json/2/<модель>/<метод>`. Працює без жодного рядка коду в модулі.
2. **Свої адреси** — коли формат відповіді має бути стабільним і не залежати від полів моделі.

| Запит | Відповідь |
|---|---|
| `GET /library/api/v1/books?search=&limit=&offset=` | `{"total": …, "items": […]}` |
| `GET /library/api/v1/books/<id>` | одна книга або 404 |
| `POST /library/api/v1/books` | 201 і створена книга; 422 з поясненням, якщо дані неправильні |

Вхід — за API-ключем користувача: аватар → **My Preferences → Security → API Keys**.
Запит виконується з правами власника ключа, тому книги контролер читає без `sudo()`.

```bash
export ODOO_URL=http://localhost:8069 ODOO_DB=library_additional
read -rs ODOO_API_KEY && export ODOO_API_KEY
python additional/odoo_school_library_api/examples/json2_client.py
```

Ключ — це пароль: не пишіть його в коді, не надсилайте в чат і не комітьте.

## Що спробувати самостійно

- Додайте в імпорт колонку для читача (`reader_id`). Що робити, якщо контакту з таким іменем немає?
- Додайте в API `PATCH /library/api/v1/books/<id>`. Які поля дозволите змінювати?
- Додайте у форму заявки поле та простежте його шлях: HTML → контролер → модель → форма бібліотекаря.
- Форма заявки публічна й не захищена від ботів. Подивіться, як `website` підключає reCAPTCHA (параметр `captcha` маршруту).
