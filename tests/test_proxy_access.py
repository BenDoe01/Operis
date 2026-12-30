import http.client, json, os, sys, tempfile, threading, unittest
from email.message import Message
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from proxy_access import ProxyAccess, valid_redirect, valid_https_origin
from server import Store, Handler, BoundedHTTPServer

ORIGIN = 'https://operis.example.test'
HOST = 'operis.example.test'
TOKEN = 'a' * 64  # fictional test value, never a deployment credential

class ProxyPolicyTests(unittest.TestCase):
    def test_strict_settings(self):
        env = {'OPERIS_HTTPS_ORIGIN': ORIGIN, 'OPERIS_PROXY_IP': '172.30.45.1', 'OPERIS_PROXY_TOKEN': TOKEN}
        p = ProxyAccess.from_env(env)
        self.assertEqual(p.origin, ORIGIN)
        self.assertEqual(ProxyAccess.from_env({}).origin, '')
        for origin in ('http://operis.example.test', ORIGIN+'/', ORIGIN+':443', 'https://*.example.test', 'https://127.0.0.1', 'https://a@b.test', 'https://a.test?q=1'):
            self.assertFalse(valid_https_origin(origin))
            with self.assertRaises(ValueError):
                ProxyAccess.from_env({**env, 'OPERIS_HTTPS_ORIGIN': origin})
        for key, value in [('OPERIS_PROXY_IP','8.8.8.8'),('OPERIS_PROXY_TOKEN',''),('OPERIS_PROXY_IP','')]:
            with self.assertRaises(ValueError): ProxyAccess.from_env({**env, key:value})
        self.assertTrue(valid_redirect(ORIGIN+'/oauth/google/callback', env))
        self.assertFalse(valid_redirect('https://evil.example.test/oauth/google/callback', env))
        self.assertTrue(valid_redirect('http://127.0.0.1:8101/oauth/google/callback', {}))
        self.assertFalse(valid_redirect(ORIGIN+'/oauth/google/callback', {}))

    def test_peer_headers_and_no_downgrade(self):
        a = ProxyAccess(ORIGIN, '172.30.45.1', TOKEN)
        h = Message(); h['Host']=HOST; h['X-Forwarded-Proto']='https'; h['X-Operis-Proxy-Token']=TOKEN
        self.assertEqual(a.request_origin(h,'172.30.45.1'),ORIGIN)
        self.assertIsNone(a.request_origin(h,'172.30.45.2'))
        self.assertIsNone(ProxyAccess().request_origin(h,'172.30.45.1'))
        h['X-Forwarded-Proto']='https'; self.assertIsNone(a.request_origin(h,'172.30.45.1'))
        del h['X-Forwarded-Proto']; h['X-Forwarded-Proto']='https'
        h['Host']=HOST; self.assertIsNone(a.request_origin(h,'172.30.45.1'))
        del h['Host']; h['Host']='localhost'; self.assertIsNone(a.request_origin(h,'172.30.45.1'))
        del h['X-Forwarded-Proto']; del h['X-Operis-Proxy-Token']
        self.assertEqual(a.request_origin(h,'172.30.45.1'),'http://localhost')

class ProxyHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(); cls.s=Store(Path(cls.tmp.name)/'test.sqlite3')
        cls.s.add_user('fiction','fictional-test-only-password')
        cls.http=BoundedHTTPServer(('127.0.0.1',0),Handler); cls.http.store=cls.s
        # Simulated trusted peer; production settings only accept RFC1918 IPv4.
        cls.http.proxy_access=ProxyAccess(ORIGIN,'127.0.0.1',TOKEN)
        threading.Thread(target=cls.http.serve_forever,daemon=True).start()
    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown(); cls.http.server_close(); cls.tmp.cleanup()
    def call(self,path='/',body=None,headers=None):
        conn=http.client.HTTPConnection('127.0.0.1', self.http.server_port,timeout=5)
        if body is not None:
            headers={'Content-Type':'application/json','X-Operis-Request':'1',**(headers or {})}
        try:
            conn.request('POST' if body is not None else 'GET',path, None if body is None else json.dumps(body),headers or {})
            r=conn.getresponse();return r.status,dict(r.getheaders()),r.read()
        finally: conn.close()
    def valid(self,**extra):return {'Host':HOST,'X-Forwarded-Proto':'https','X-Operis-Proxy-Token':TOKEN,**extra}
    def test_public_page_and_login_cookie(self):
        self.assertEqual(self.call(headers=self.valid())[0],200)
        body={'name':'fiction','password':'fictional-test-only-password'}
        self.assertEqual(self.call('/api/login',body,self.valid())[0],403)
        self.assertEqual(self.call('/api/login',body,self.valid(Origin='https://evil.example.test'))[0],403)
        code,headers,_=self.call('/api/login',body,self.valid(Origin=ORIGIN));self.assertEqual(code,200)
        cookie=headers['Set-Cookie'];self.assertIn('; Secure',cookie);self.assertIn('HttpOnly',cookie)
        session=cookie.split(';')[0]
        self.assertEqual(self.call('/api/spaces',headers=self.valid(Cookie=session))[0],200)
        status,headers,_=self.call('/api/logout',{},self.valid(Origin=ORIGIN,Cookie=session));self.assertEqual(status,200);self.assertIn('; Secure',headers['Set-Cookie'])
        self.assertEqual(self.call('/api/spaces',headers=self.valid(Cookie=session))[0],401)
    def test_block_spoofing_and_local_fallback(self):
        self.assertEqual(self.call(headers={'Host':HOST})[0],403)
        self.assertEqual(self.call(headers=self.valid(**{'X-Forwarded-Proto':'http'}))[0],403)
        self.assertEqual(self.call(headers=self.valid(**{'X-Operis-Proxy-Token':'b'*64}))[0],403)
        self.assertEqual(self.call(headers=self.valid(Host='untrusted.example.test'))[0],403)
        self.assertEqual(self.call()[0],200)
        code,headers,_=self.call('/api/login',{'name':'fiction','password':'fictional-test-only-password'});self.assertEqual(code,200);self.assertNotIn('; Secure',headers['Set-Cookie'])

if __name__=='__main__':unittest.main()
