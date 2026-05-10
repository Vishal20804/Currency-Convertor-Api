import requests
import logging
from datetime import datetime, timedelta
from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

class CurrencyRateCache(models.Model):

    _name = 'currency.rate.cache'
    _description = 'Cached Exchange Rates'
    _rec_name = 'currency_pair'
    
    currency_pair = fields.Char(string='Currency Pair', required=True, index=True)
    from_currency = fields.Char(string='From Currency', required=True)
    to_currency = fields.Char(string='To Currency', required=True)
    rate = fields.Float(string='Exchange Rate', required=True)
    last_update = fields.Datetime(string='Last Update', default=fields.Datetime.now)
    
    _sql_constraints = [
            ('unique_currency_pair', 'unique(currency_pair)', 'Currency pair must be unique!')
        ]

class CurrencyConverterWizard(models.TransientModel):
    _name = 'currency.converter.wizard'
    _description = 'Convert Currency Using ExchangeRate-API'
    
    amount = fields.Float(string='Amount', required=True, default=1.0)
    from_currency = fields.Selection([
        ('USD', 'USD - US Dollar'),
        ('EUR', 'EUR - Euro'),
        ('GBP', 'GBP - British Pound'),
        ('JPY', 'JPY - Japanese Yen'),
        ('CAD', 'CAD - Canadian Dollar'),
        ('AUD', 'AUD - Australian Dollar'),
        ('CHF', 'CHF - Swiss Franc'),
        ('CNY', 'CNY - Chinese Yuan'),
        ('INR', 'INR - Indian Rupee'),
    ], string='From Currency', required=True, default='USD')
    
    to_currency = fields.Selection([
        ('USD', 'USD - US Dollar'),
        ('EUR', 'EUR - Euro'),
        ('GBP', 'GBP - British Pound'),
        ('JPY', 'JPY - Japanese Yen'),
        ('CAD', 'CAD - Canadian Dollar'),
        ('AUD', 'AUD - Australian Dollar'),
        ('CHF', 'CHF - Swiss Franc'),
        ('CNY', 'CNY - Chinese Yuan'),
        ('INR', 'INR - Indian Rupee'),
    ], string='To Currency', required=True, default='EUR')
    
    converted_amount = fields.Float(string='Converted Amount', readonly=True)
    exchange_rate = fields.Float(string='Exchange Rate', readonly=True)
    rate_source = fields.Selection([
        ('api', 'Live API Call'),
        ('cache', 'Cached Rate'),
    ], string='Rate Source', readonly=True, default='api')
    use_cache = fields.Boolean(string='Use Cache', default=True, 
                               help='Use cached rates to save API calls')
    
    def _get_api_key(self):
        api_key = self.env['ir.config_parameter'].sudo().get_param('currency_converter.api_key')
        if not api_key:
            raise UserError(_('''
                API Key Not Configured!
                
                Please configure your API key:
                1. Get free key from: https://app.exchangerate-api.com/sign-up
                Or via Technical → System Parameters with key 'currency_converter.api_key'
            '''))
        return api_key
    
    def _get_cached_rate(self, from_curr, to_curr):
        if not self.use_cache:
            return None
        cache_duration_hours = int(self.env['ir.config_parameter'].sudo().get_param(
            'currency_converter.cache_duration', 6))
        currency_pair = f"{from_curr}/{to_curr}"
        cached = self.env['currency.rate.cache'].search([
            ('currency_pair', '=', currency_pair)
        ], limit=1)
        
        if cached:
            age = datetime.now() - cached.last_update
            if age < timedelta(hours=cache_duration_hours):
                _logger.info(f"Using cached rate for {currency_pair}: {cached.rate}")
                return cached.rate
            else:
                _logger.info(f"Cache expired for {currency_pair}")
        return None
    
    def _save_to_cache(self, from_curr, to_curr, rate):
        currency_pair = f"{from_curr}/{to_curr}"
        existing = self.env['currency.rate.cache'].search([
            ('currency_pair', '=', currency_pair)
        ], limit=1)
        
        if existing:
            existing.write({
                'rate': rate,
                'last_update': fields.Datetime.now()
            })
        else:
            self.env['currency.rate.cache'].create({
                'currency_pair': currency_pair,
                'from_currency': from_curr,
                'to_currency': to_curr,
                'rate': rate,
                'last_update': fields.Datetime.now()
            })
        _logger.info(f"Saved to cache: {currency_pair} = {rate}")
    
    def _call_exchange_api(self):
        api_key = self._get_api_key()
        # Clean base URL
        base_url = "https://v6.exchangerate-api.com/v6/latest"
        
        # Query parameters (not URL string concatenation!)
        params = {
                'base': self.from_currency
            }
        # Headers
        headers = {
                'Authorization': f'Bearer {api_key}', 
                'Content-Type': 'application/json',
                'Accept': 'application/json'
            }
        
        # For ExchangeRate-API v6, key must be in URL path
        # But we structure it professionally
        url = f"https://v6.exchangerate-api.com/v6/{api_key}/latest/{self.from_currency}"
        
        _logger.info(f"Calling ExchangeRate API for {self.from_currency} to {self.to_currency}")
        
        try:
            # Make the request with timeout and proper error handling
            response = requests.get(
                url, 
                timeout=10,
                headers={'Accept': 'application/json'}
            )
            
            # Raise exception for bad status codes
            response.raise_for_status()
            
            data = response.json()
            # Check API response status
            if data.get('result') == 'error':
                error_type = data.get('error-type')
                if error_type == 'invalid-key':
                    raise UserError(_('❌ Invalid API Key! Please check your API key in settings.'))
                elif error_type == 'inactive-account':
                    raise UserError(_('❌ API account inactive. Please check your subscription.'))
                elif error_type == 'quota-reached':
                    raise UserError(_('❌ Monthly API limit reached (1,500 requests). Upgrade or wait for next month.'))
                else:
                    raise UserError(_(f'API Error: {error_type}'))
            
            # Extract rate
            rate = data['conversion_rates'].get(self.to_currency)
            
            if not rate:
                raise UserError(_(f'Currency {self.to_currency} not supported by API'))
            
            return rate
            
        except requests.exceptions.HTTPError as e:
            if e.response.status_code == 401:
                raise UserError(_('❌ Authentication Failed! Invalid API Key.'))
            elif e.response.status_code == 403:
                raise UserError(_('❌ Access Forbidden! API key may have expired or exceeded limit.'))
            elif e.response.status_code == 404:
                raise UserError(_('❌ API Endpoint Not Found. Check API URL.'))
            else:
                raise UserError(_(f'HTTP Error {e.response.status_code}: {str(e)}'))
                
        except requests.exceptions.ConnectionError:
            raise UserError(_('❌ No Internet Connection! Please check your network and try again.'))
            
        except requests.exceptions.Timeout:
            raise UserError(_('❌ Request Timeout! The API is taking too long to respond. Try again later.'))
            
        except requests.exceptions.RequestException as e:
            raise UserError(_(f'❌ API Request Failed: {str(e)}'))
    
    def action_convert(self):
        if not self.amount:
            raise UserError(_('Please enter an amount to convert'))
        
        if self.amount <= 0:
            raise UserError(_('Amount must be greater than zero'))
        
        if self.from_currency == self.to_currency:
            self.exchange_rate = 1.0
            self.converted_amount = self.amount
            self.rate_source = 'cache'
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Same Currency'),
                    'message': f'Amount remains {self.amount} {self.from_currency}',
                    'type': 'info',
                    'sticky': False,
                }
            }
        
        # Try cache first
        rate = self._get_cached_rate(self.from_currency, self.to_currency)
        
        if rate:
            self.rate_source = 'cache'
            _logger.info(f"Using cached rate: {rate}")
        else:
            # Call API
            rate = self._call_exchange_api()
            self.rate_source = 'api'
            # Save to cache
            self._save_to_cache(self.from_currency, self.to_currency, rate)
        
        # Calculate converted amount
        
        self.exchange_rate = rate
        self.converted_amount = self.amount * rate
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'currency.converter.wizard',
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
            'context': self.env.context,
        }
    
    def action_clear_cache(self):
        self.env['currency.rate.cache'].search([]).unlink()
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Cache Cleared'),
                'message': 'All cached exchange rates have been cleared.',
                'type': 'success',
                'sticky': False,
            }
        }

