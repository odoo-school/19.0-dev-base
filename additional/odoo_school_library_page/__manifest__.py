{
    'name': 'Odoo School Library: Website Pages',
    'summary': 'Workshop example: a whole website page from a module - a static page and a page with live data',
    'author': 'Odoo School',
    'website': 'https://odoo.school/',
    'category': 'Website',
    'license': 'OPL-1',
    'version': '19.0.1.0.0',

    # odoo_school_library_request - сторінка веде на форму заявки /library/request,
    # звідти ж приходить модель книги (odoo_school_library)
    'depends': [
        'website',
        'odoo_school_library_request',
    ],

    # Порядок: спершу сторінка, потім меню, яке на неї посилається
    'data': [
        'data/website_page_data.xml',
        'data/website_menu_data.xml',
        'views/library_books_templates.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            'odoo_school_library_page/static/src/scss/library_pages.scss',
        ],
    },

    'installable': True,
    'auto_install': False,
}
