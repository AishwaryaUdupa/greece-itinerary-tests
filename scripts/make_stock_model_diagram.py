"""Writes docs/stock-model-diagram.svg (one-page picture of the whole trader ERP). Run: python3 scripts/make_stock_model_diagram.py"""
W,H=1200,900
o=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="Arial, Helvetica, sans-serif">',
'<defs><marker id="a" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" fill="#44505c"/></marker></defs>',
f'<rect width="{W}" height="{H}" fill="#f7f8fa"/>',
'<text x="30" y="40" font-size="22" font-weight="700" fill="#1b2733">Trader ERP: the whole stock model</text>',
'<text x="30" y="62" font-size="13" fill="#55616d">All prices, volatility, fees and investor limits are assumptions. Decision support only: places no orders. Not financial advice.</text>']
COL={'in':('#e8eef5','#5b7893'),'door':('#e6f2ec','#4f8a6b'),'go':('#e9f0fb','#4a72b8'),'no':('#fbeceb','#b5524b'),'rec':('#fdf3e1','#b8873a'),'out':('#efeaf6','#7a64a8')}
def box(x,y,w,h,t,k,sub=None):
    f,s=COL[k]; o.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{f}" stroke="{s}" stroke-width="1.5"/>')
    ty=y+h/2+(-5 if sub else 5)
    o.append(f'<text x="{x+w/2}" y="{ty}" font-size="13" font-weight="700" text-anchor="middle" fill="#1b2733">{t}</text>')
    if sub: o.append(f'<text x="{x+w/2}" y="{ty+16}" font-size="11" text-anchor="middle" fill="#55616d">{sub}</text>')
def arrow(x1,y1,x2,y2,label=None):
    o.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#44505c" stroke-width="1.5" marker-end="url(#a)"/>')
    if label: o.append(f'<text x="{(x1+x2)/2+6}" y="{(y1+y2)/2-4}" font-size="11" fill="#44505c">{label}</text>')
def band(y,t): o.append(f'<text x="30" y="{y}" font-size="12" font-weight="700" letter-spacing="1" fill="#7b8794">{t}</text>')
band(92,'1  INPUTS')
box(30,102,300,56,'Bank fair values','in','banks.csv (valuation model)')
box(450,102,300,56,'FX pressure graph','in','calm / watch / stress')
box(870,102,300,56,'Market quote','in','BBV source not confirmed yet')
band(192,'2  FRONT DOOR (gateway)')
box(30,202,170,60,'Trader desk','door','roles set by admin')
for i,(t,s) in enumerate([('Token + bank','HMAC signed'),('Failure throttle','retry, reroute, wait'),('Input check','blank, null, invalid'),('Duplicate hash','SHA-256, 1 h')]):
    box(240+i*190,202,170,60,t,'door',s)
arrow(200,232,240,232)
for i in range(3): arrow(410+i*190,232,430+i*190,232)
box(1000,202,170,60,'GO / NO GO','go','7 gates, any fail = NO GO')
arrow(1020,262,320,330,'NO GO: nothing queued')
arrow(1100,262,1100,330,'GO')
band(318,'3  OUTCOME')
box(30,330,580,70,'Recommendation (recommend.py)','no','a fix for each failed gate  +  alternatives from 600 simulated paths, price steps at 25 / 50 / 75 / 90% of reach')
box(840,330,330,70,'Kafka queue','go','partitioned by bank, FIFO, one worker per partition, bank locks')
arrow(1005,400,1005,430)
box(840,430,330,60,'Pipeline','go','value, propose, simulate 2000 paths, critique, rank')
arrow(1005,490,1005,520)
box(840,520,330,56,'Human approval, audit log','go','route set by position size')
band(468,'4  COMPETING BUYERS AND INVESTORS')
box(30,480,260,80,'Tier queue (slow / fast pointers)','rec','same-limit buyers wait in turn; exit price per tick')
arrow(290,520,330,520)
box(330,480,260,80,'Investor matrix','rec','rows: exit prices. cols: investors')
box(330,590,260,70,'COST  REVENUE  REFINANCE  BOTH','rec','or no category when no limit is reached')
arrow(460,560,460,590)
arrow(590,625,640,625)
box(640,590,170,70,'Dynamic programming','rec','best sale split / trades')
band(700,'5  ALERTS')
arrow(725,660,725,730)
box(560,730,330,60,'Recommender service','rec','price surge, better value, better buy')
box(30,730,330,60,'Currency service','in','one mail when down, one when recovered')
arrow(360,760,560,760)
box(560,830,330,50,'Notification service (email)','out')
arrow(725,790,725,830)
arrow(195,790,560,855)
box(930,830,240,50,'User','out')
arrow(890,855,930,855)
o.append('</svg>')
open('docs/stock-model-diagram.svg','w').write('\n'.join(o))
