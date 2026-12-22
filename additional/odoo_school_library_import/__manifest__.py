{
    'name': 'Odoo School Library: Book Import',
    'summary': 'Workshop: import books from an Excel (.xlsx) or CSV file with a wizard',
    'author': 'Odoo School',
    'website': 'https://odoo.school/',
    'category': 'Customizations',
    'license': 'OPL-1',
    'version': '19.0.1.0.0',

    'depends': [
        'odoo_school_library',
    ],

    # openpyxl вже є в requirements.txt самої Odoo (на ньому працює
    # стандартний імпорт), але модуль використовує його напряму - тому
    # оголошуємо залежність явно: без бібліотеки модуль не встановиться
    'external_dependencies': {
        'python': ['openpyxl'],
    },

    'data': [
        'security/ir.model.access.csv',

        'wizards/odoo_school_library_book_import_views.xml',
    ],

    'installable': True,
    'auto_install': False,
}
