"""No sockets: exercise HTTP route handling, assets, and JS questionnaire checks."""
from pathlib import Path
from html.parser import HTMLParser
import subprocess
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import server

class Markup(HTMLParser):
    def __init__(self):super().__init__();self.ids=[];self.resources=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if 'id' in a:self.ids.append(a['id'])
        if tag in ('script','img') and a.get('src'):self.resources.append(a['src'])
        if tag=='link' and a.get('href'):self.resources.append(a['href'])

class LandingTests(unittest.TestCase):
    def get(self,path):
        h=object.__new__(server.Handler);h.path=path;out=[]
        h.send_bytes=lambda status,body,mime='':out.append((status,body,mime))
        h.json=lambda status,body:out.append((status,body,'json'))
        h.do_GET();return out[0]
    def test_portal_deep_links(self):
        for path in ['/','/ai-strategy','/login','/mypage']:
            status,body,_=self.get(path)
            self.assertEqual(status,200,path);self.assertIn(b'id="home-page"',body)
    def test_previous_tools_remain_available(self):
        for path,filename in [('/rule-strategies','rules.html'),('/strategy-compare','four.html'),('/research','index.html'),('/index.html','index.html'),('/backtest','legacy.html'),('/legacy.html','legacy.html')]:
            status,body,_=self.get(path);self.assertEqual(status,200);self.assertEqual(body,(server.STATIC/filename).read_bytes())
    def test_missing_and_traversal_rejected(self):
        for path in ['/missing','/../server.py','/%2e%2e/server.py']:self.assertEqual(self.get(path)[0],404)
    def test_unique_ids_and_resources(self):
        p=Markup();p.feed((server.STATIC/'home.html').read_text());self.assertEqual(len(p.ids),len(set(p.ids)))
        for resource in p.resources:self.assertEqual(self.get(resource)[0],200,resource)
    def test_account_client_state(self):
        r=subprocess.run(['node','--test','tests/test_account_client.js'],cwd=ROOT,capture_output=True,text=True)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
    def test_offline_bundle_has_no_missing_assets(self):
        p=Markup();p.feed((ROOT/'FolioLab.html').read_text())
        self.assertTrue(all(r.startswith('data:') for r in p.resources),p.resources)
        html=(ROOT/'FolioLab.html').read_text();self.assertNotIn('FolioRisk',html);self.assertNotIn('risk-form',html)

if __name__=='__main__':unittest.main()
