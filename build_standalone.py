"""Build offline landing preview and the existing research UI preview."""
from pathlib import Path
import base64

BASE=Path(__file__).resolve().parent

def inline_service(html):
    html=html.replace('<script src="/ai-connection.js" defer></script>','')
    css=(BASE/'static/service.css').read_text()
    js=(BASE/'static/service.js').read_text().replace('</script','<\\/script')
    html='\n'.join(line.rstrip() for line in html.replace('<script src="/service.js" defer></script>','').split('\n'))
    return html.replace('<link rel="stylesheet" href="/service.css">','<style>'+css+'</style>').replace('</body>','<script>'+js+'</script></body>')

html=(BASE/'static/index.html').read_text()
css=(BASE/'static/research.css').read_text()
app=(BASE/'static/app.js').read_text().replace('</script','<\\/script')
html=html.replace('<link rel="stylesheet" href="/research.css"><script src="/app.js" defer></script>','<style>'+css+'</style>')
html=html.replace('class="brand" href="/"','class="brand" href="FolioLab.html"')
html=html.replace('<script src="/app.js" defer></script>','')
html=html.replace('<link rel="stylesheet" href="/research.css">','<style>'+css+'</style>')
html=html.replace('</body>','<script>'+app+'</script></body>')
html=html.replace('<script src="/analysis-reports.js" defer></script>', '<script>'+(BASE/'static/analysis-reports.js').read_text().replace('</script','<\\/script')+'</script>')
for sheet in ['theme.css','investment.css','analysis-reports.css']:
    html=html.replace('<link rel="stylesheet" href="/'+sheet+'">','<style>'+(BASE/'static'/sheet).read_text()+'</style>')
logo='data:image/svg+xml;base64,'+base64.b64encode((BASE/'static/folio-mark.svg').read_bytes()).decode()
html=html.replace('/folio-mark.svg',logo)
(BASE/'FolioLab-research.html').write_text(inline_service(html),encoding='utf-8')
html=(BASE/'static/home.html').read_text()
html=html.replace('<link rel="stylesheet" href="/home.css">','<style>'+(BASE/'static/home.css').read_text()+'</style>')
html=html.replace('<link rel="stylesheet" href="/theme.css">','<style>'+(BASE/'static/theme.css').read_text()+'</style>')
html=html.replace('<script src="/account.js" defer></script><script src="/home.js" defer></script>','')
logo='data:image/svg+xml;base64,'+base64.b64encode((BASE/'static/folio-mark.svg').read_bytes()).decode()
html=html.replace('/folio-mark.svg',logo)
html=html.replace('href="/backtest"','href="http://127.0.0.1:8765/backtest"')
for route in ['/strategy-hub','/portfolio-diagnosis','/stock-analysis','/experiment-lab']:
    html=html.replace('href="'+route+'"','href="http://localhost:8765'+route+'"')
for route in ['/ai-strategy','/login','/mypage','/']:
    html=html.replace('href="'+route+'"','href="#'+route+'"')
scripts=''.join('<script>'+(BASE/('static/'+f)).read_text().replace('</script','<\\/script')+'</script>' for f in ['account.js','home.js'])
html=html.replace('</body>',scripts+'</body>').replace('\n  \n','\n')
(BASE/'FolioLab.html').write_text(inline_service(html),encoding='utf-8')
print('Built FolioLab.html (landing) and FolioLab-research.html (analysis UI).')
