"""Verify the admin login boundary using Django's real request and CSRF machinery."""
from pathlib import Path
import secrets
import sys
import unittest
from unittest.mock import Mock, patch

from django.conf import settings
from django.middleware.csrf import get_token
from django.test import RequestFactory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from postgresManager import utils
if not settings.configured:
    settings.configure(SECRET_KEY=secrets.token_urlsafe(32), ALLOWED_HOSTS=['testserver'], USE_I18N=False)
import django
django.setup()


class AdminAccess(unittest.TestCase):
    def setUp(self):
        self.acl = Mock()
        modules = {'plogical.acl': self.acl, 'plogical.httpProc': Mock(),
                   'plogical.CPNLogFileWriter': Mock()}
        mocks = patch.dict(sys.modules, modules)
        mocks.start()
        self.addCleanup(mocks.stop)
        from postgresManager import views
        self.views = views

    def request(self, token=True):
        request = RequestFactory().post('/plugins/postgresManager/admin/')
        request.session = {'userID': 1}
        if token:
            request.META['HTTP_X_CSRFTOKEN'] = get_token(request)
            request.COOKIES[settings.CSRF_COOKIE_NAME] = request.META['CSRF_COOKIE']
        return request

    def test_denied_before_credential_read_or_service_action(self):
        self.acl.ACLManager.loadedACL.return_value = {'admin': 0}
        with patch.object(self.views.utils, 'admin_context') as secrets, \
             patch.object(self.views.utils, 'service_control') as service:
            self.assertEqual(self.views.api_init_admin(self.request()).status_code, 403)
            self.assertEqual(self.views.api_control(self.request()).status_code, 403)
            secrets.assert_not_called()
            service.assert_not_called()

    def test_owner_requires_csrf_and_receives_uncached_response(self):
        self.acl.ACLManager.loadedACL.return_value = {'admin': 1}
        with patch.object(self.views.utils, 'is_installed', return_value=True), \
             patch.object(self.views.utils, 'ensure_admin_credentials', return_value=(True,'ready')), \
             patch.object(self.views.utils, 'admin_context', return_value={}) as context:
            self.assertEqual(self.views.api_init_admin(self.request(False)).status_code, 403)
            context.assert_not_called()
            response = self.views.api_init_admin(self.request())
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response['Cache-Control'], 'no-store')
            context.assert_called_once()


if __name__ == '__main__':
    unittest.main()
