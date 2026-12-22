{
    'name': 'Odoo School Library: Website Block',
    'summary': 'Workshop: an own website block (snippet) "How to borrow a book"',
    'author': 'Odoo School',
    'website': 'https://odoo.school/',
    'category': 'Website',
    'license': 'OPL-1',
    'version': '19.0.1.0.0',

    # odoo_school_library_request - кнопка блоку веде на /library/request
    'depends': [
        'website',
        'odoo_school_library_request',
    ],

    # Порядок: спершу сам блок, потім його реєстрація в панелі редактора
    'data': [
        'views/snippets/s_library_steps.xml',
        'views/snippets/snippets.xml',
    ],
    'assets': {
        'web.assets_frontend': [
            'odoo_school_library_snippet/static/src/snippets/s_library_steps/000.scss',
        ],
    },

    'installable': True,
    'auto_install': False,
}
