{
    'name': 'Odoo School Library: Website Request',
    'summary': 'Workshop: a public website form that creates a book request with an attached file',
    'author': 'Odoo School',
    'website': 'https://odoo.school/',
    'category': 'Customizations',
    'license': 'OPL-1',
    'version': '19.0.1.0.0',

    # website - публічна сторінка з website.layout і конструктор форм (Form snippet),
    # odoo_school_library - модель книги з уроку 6.6
    'depends': [
        'website',
        'odoo_school_library',
    ],

    'data': [
        'security/ir.model.access.csv',

        'data/website_form_data.xml',

        'views/odoo_school_library_request_views.xml',
        'views/odoo_school_library_request_templates.xml',
    ],

    'installable': True,
    'auto_install': False,
}
