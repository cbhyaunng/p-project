"""Build a UI-only preview; all price lookup and analysis require the server."""
from pathlib import Path

BASE=Path(__file__).resolve().parent
html=(BASE/'static/index.html').read_text()
css=(BASE/'static/research.css').read_text()
app=(BASE/'static/app.js').read_text().replace('</script','<\\/script')
html=html.replace('<link rel="stylesheet" href="/research.css"><script src="/app.js" defer></script>','<style>'+css+'</style>')
html=html.replace('</body>','<script>'+app+'</script></body>')
out=BASE/'FolioLab.html'
out.write_text(html,encoding='utf-8')
print(f'Built UI preview: {out.name} ({out.stat().st_size:,} bytes); server required for analysis')
