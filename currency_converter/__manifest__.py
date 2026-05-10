{
    'name': 'Currency Converter - Professional API Integration',
    'version': '18.0.1.0.0',
    'category': 'Tools',
    'summary': 'Convert currencies using live exchange rates',
    'description': """
        Professional API Integration Example:
        - Header-based authentication
        - ExchangeRate-API integration
        - Multi-currency support
        - Rate caching to respect API limits
        - Scheduled updates via cron
    """,
    'author': 'Vishal',
    'depends': ['base', 'sale'],  # sale for advanced example
    'data': [
        'security/ir.model.access.csv',
        'views/currency_converter_views.xml',
        'views/menu_views.xml',
    ],
    'installable': True,
    'application': True,
    'auto_install': False,
}