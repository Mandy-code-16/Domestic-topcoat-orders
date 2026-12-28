"""Domestic topcoat orders. Run with streamlit run app.py."""
import io
import re
import pandas as pd
import streamlit as st
import altair as alt

V=dict(zip('STABCUNKVJLRQ',['Yungchi','AKZO NOBEL(Taiwan)','AKZO NOBEL','Beckers','Nan Pao','Quali Poly','Nippon','Kansai','Valspar','Valspar (SW)','KCC','Noroo','Paoqun']))
R=dict(zip('123456789AB','PU PE EPOXY PVC PVDF SMP AC WB IP PVB PVF'.split()))
C={k:v for keys,v in [('0','Clear'),('1R','Red'),('O2','Orange'),('3','Yellow'),('Y','Review Y (Yellow / Gray)'),('4G','Green'),('5L','Blue'),('V6','Violet'),('N7','Brown'),('THW8','White'),('AC9','Gray'),('B','Black'),('S','Silver'),('M','Metallic')] for k in keys}
ORDER,CODE='ORDER_NUMBER','TOPPAINT_NO'
LINE,TYPE,VENDOR,RESIN,COLOR='CCL','Order Type','Supplier','Resin System','Color Group'
N,POS,SHARE='Orders','Supplier Rank','Share of Supplier Orders (%)'
D='D - Domestic'
UNKNOWN='Unknown'

DATE='PRODUCTION_DATE'
MONTHS='Active Months'
FIELDS=[ORDER,CODE,DATE,'DUMMY_CODE','LINE','OUTPUT_COIL_NO','ORDER_CUSTOMER','CUSTOMER_NAME_ABBR','Source_File']

def production_dates(series,dayfirst=True):
    a=series.astype('string').str.strip().str.replace(r'\.0+$','',regex=True)
    out=pd.Series(pd.NaT,index=a.index,dtype='datetime64[ns]')
    serial=pd.to_numeric(a,errors='coerce').between(20000,80000).fillna(False)
    out.loc[serial]=pd.to_datetime(pd.to_numeric(a[serial]).astype(float),unit='D',origin='1899-12-30')
    year=a.str.match(r'^\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|^\d{8}$',na=False)
    for mask,day in [(year,False),(~serial & ~year,dayfirst)]:
        out.loc[mask]=pd.to_datetime(a[mask],errors='coerce',format='mixed',dayfirst=day)
    return out.dt.normalize()

def norm(t):
    return re.sub('[^A-Z0-9]','',str(t).upper())
def locate(rows):
    for i,row in enumerate(rows):
        names=[norm(x) for x in row]
        if all(norm(x) in names for x in [ORDER,CODE]):
            if any(names.count(norm(x))!=1 for x in [ORDER,CODE]):
                raise ValueError('A required column appears more than once.')
            return i,[names.index(norm(x)) for x in FIELDS if norm(x) in names]
    return None

@st.cache_data(max_entries=6,show_spinner=False)
def read_file(name,data):
    result={}
    if name.lower().endswith('.csv'):
        for enc in ['utf-8-sig','cp950','cp1258','latin1']:
            try:
                txt=data.decode(enc)
                break
            except UnicodeDecodeError:
                pass
        for sep in [',','\t',';','|']:
            import csv
            import itertools
            head=locate(itertools.islice(csv.reader(io.StringIO(txt),delimiter=sep),40))
            if head:
                i,idx=head
                df=pd.read_csv(io.StringIO(txt),sep=sep,skiprows=i,header=0,usecols=sorted(idx),dtype=str,keep_default_na=False,skip_blank_lines=False)
                result['CSV']=df.iloc[:,[sorted(idx).index(j) for j in idx]].copy()
                break
    else:
        with pd.ExcelFile(io.BytesIO(data)) as book:
            for sheet in book.sheet_names:
                head=locate(book.parse(sheet,header=None,nrows=40,keep_default_na=False).values)
                if head:
                    i,idx=head
                    df=book.parse(sheet,header=i,usecols=sorted(idx),dtype=str,keep_default_na=False)
                    result[sheet]=df.iloc[:,[sorted(idx).index(j) for j in idx]].copy()
    if not result:
        raise ValueError('The first 40 rows must include ORDER_NUMBER and TOPPAINT_NO on the same header row.')
    for df in result.values():
        df.columns=[next(k for k in FIELDS if norm(k)==norm(c)) for c in df.columns]
        if 'DUMMY_CODE' not in df:
            df['DUMMY_CODE']='[MISSING COLUMN]'
        for key in FIELDS:
            if key not in df:
                df[key]='' 
        for col in df:
            df[col]=df[col].fillna('').astype(str).str.strip()
            if col in [ORDER,CODE,'LINE','DUMMY_CODE']:
                df[col]=df[col].str.upper()
        df.drop(df.index[df[ORDER].eq('') & df[CODE].eq('')],inplace=True)
    return result

POSITIONS=(2,3,7)
def decode(df,positions=POSITIONS):
    x=df.copy()
    if '_date' not in x:
        x['_date']=production_dates(x[DATE])
    o=x[ORDER]
    x[TYPE]='Other or missing order number'
    for pattern,label in [('^D',D),('^P','P - Export'),('^W[0-9]','W + digit - Stock'),('^W[A-Z]','W + letter - Advance production for export')]:
        x.loc[o.str.match(pattern),TYPE]=label
    for field,mapping,pos in zip([VENDOR,RESIN,COLOR],[V,R,C],positions):
        x[field]=x[CODE].str[pos-1].map(mapping).fillna(UNKNOWN)
    return x

def rank(x):
    pairs=x.drop_duplicates([ORDER,CODE])
    a=pairs.groupby([VENDOR,CODE,RESIN,COLOR]).size().rename(N).reset_index()
    a[POS]=a.groupby(VENDOR)[N].rank(method='dense',ascending=False).astype(int)
    a[SHARE]=(100*a[N]/a[VENDOR].map(pairs.groupby(VENDOR)[ORDER].nunique())).round(2)
    a['Overall Rank']=a[N].rank(method='dense',ascending=False).astype(int)
    first=x.groupby([CODE,ORDER])['_date'].min().reset_index()
    first['Month']=first['_date'].dt.strftime('%Y-%m')
    a[MONTHS]=a[CODE].map(first.groupby(CODE)['Month'].nunique())
    a['Orders without Dates']=a[CODE].map(first['_date'].isna().groupby(first[CODE]).sum())
    a['Last Production Date']=a[CODE].map(x.groupby(CODE)['_date'].max()).dt.strftime('%Y-%m-%d')
    return a[['Overall Rank',VENDOR,POS,CODE,RESIN,COLOR,N,MONTHS,'Orders without Dates','Last Production Date',SHARE]].sort_values([N,MONTHS,CODE],ascending=[False,False,True])

def export(df,label,key):
    clean=df.copy()
    for c in clean.select_dtypes(include=['object','string']):
        clean[c]=clean[c].astype(str).str.replace(r'^([=+@-])',r"'\1",regex=True)
    st.download_button('Download '+label+' (.csv)',clean.to_csv(index=False).encode('utf-8-sig'),key+'.csv','text/csv',key=key)

def plot(a):
    if a.empty:
        st.info('No paint codes match the current filters.')
        return
    b=a.head(30)
    base=alt.Chart(b).encode(y=alt.Y(CODE+':N',sort=b[CODE].tolist(),title=None,axis=alt.Axis(labelLimit=210)),
        x=alt.X(N+':Q',scale=alt.Scale(domain=[0,max(b[N])*1.18]),axis=alt.Axis(tickMinStep=1,title='Domestic orders')),
        tooltip=[alt.Tooltip(z,type='quantitative' if z in [N,SHARE] else 'nominal') for z in [CODE,VENDOR,RESIN,COLOR,N,SHARE]])
    st.altair_chart((base.mark_bar(color='#147D79',cornerRadiusEnd=4,size=17)+base.mark_text(align='left',dx=5).encode(text=alt.Text(N+':Q',format=',d'))).properties(height=max(105,len(b)*29)),width='stretch')

from html import escape

def remove_dummy(df,flags):
    ids=df.loc[df[ORDER].str.startswith('D') & df['DUMMY_CODE'].isin(flags),ORDER].unique()
    return df.loc[~df[ORDER].isin(ids)].copy(),len(ids)

def annual_top5(frame):
    valid=frame.loc[frame['_date'].notna(),[ORDER,CODE,VENDOR,COLOR,'_date']].copy()
    valid['Year']=valid['_date'].dt.year
    first=valid.groupby(['Year',CODE,VENDOR,COLOR,ORDER],as_index=False)['_date'].min()
    first[MONTHS]=first['_date'].dt.month
    out=first.groupby(['Year',CODE,VENDOR,COLOR]).agg(**{N:(ORDER,'size'),MONTHS:(MONTHS,'nunique')}).reset_index()
    latest=valid.groupby(['Year',CODE])['_date'].max().dt.strftime('%Y-%m-%d').rename('Last Production Date')
    out=out.join(latest,on=['Year',CODE])
    out=out.sort_values(['Year',N,MONTHS,CODE],ascending=[True,False,False,True])
    out['Rank']=out.groupby('Year').cumcount()+1
    return out.loc[out['Rank']<=5,['Year','Rank',CODE,VENDOR,COLOR,N,MONTHS,'Last Production Date']]

def annual_chart(data):
    if data.empty:
        return '<p>No valid production dates for the annual ranking.</p>'
    peak=int(data[N].max())
    h=lambda v:escape(str(v))
    markup="""<style>
    .yr5{font:14px/1.35 Arial,sans-serif;color:#18364b;background:white;padding:12px 16px;margin:14px 0}
    .yr5 h2{font-size:20px;margin:0 0 7px}.yr5 p{font-size:13px;color:#485f70;margin:5px 0 12px}
    .yr5 .yearblock{break-inside:avoid;page-break-inside:avoid;margin:0 0 16px;overflow-x:auto}
    .yr5 h3{font-size:17px;margin:0;padding:7px 0;color:#116963;border-bottom:2px solid #147d79}
    .yr5 table{width:100%;border-collapse:collapse;table-layout:fixed;min-width:610px;font:inherit}
    .yr5 th,.yr5 td{text-align:left;overflow-wrap:anywhere;border-bottom:1px solid #dae5eb;padding:7px 4px}
    .yr5 th{font-size:12px;color:#40596b;background:#f0f5f8}
    .yr5 td:nth-last-child(2){text-align:right;font-weight:bold}.yr5 td:last-child{white-space:nowrap;text-align:right}.yr5 .rail{background:#e2edf0}
    .yr5 .rail i{display:block;border-top:13px solid #147d79}
    @media print{.yr5{padding:0;margin:10px 0;font-size:9.5pt}.yr5 table{min-width:0}
    .yr5 .yearblock{overflow:visible;margin-bottom:12px}.yr5 th,.yr5 td{padding:5px 3px}
    .yr5 h2{font-size:14pt}.yr5 p{font-size:9pt}.yr5 h3{font-size:12pt}
    .yr5 .intro{break-inside:avoid;break-after:avoid}}
    </style><div class="yr5"><div class="intro"><h2>Overall Top 5 by Production Year</h2>
    <p>Each order counts once per code per year. Undated records are excluded. Ties are sorted by active months, then by code.</p></div>"""
    for year,rows in data.groupby('Year'):
        markup+=f"""<div class="yearblock"><h3>{year}</h3><table><colgroup>
        <col style="width:7%"><col style="width:16%"><col style="width:20%"><col style="width:13%"><col style="width:20%"><col style="width:7%"><col style="width:17%"></colgroup>
        <thead><tr><th>Rank</th><th>Topcoat Code</th><th>Supplier</th><th>Color Group</th><th colspan="2">Orders</th><th>Last Production Date</th></tr></thead><tbody>"""
        for _,pos,key,vendor,color,count,_,latest in rows.itertuples(index=False,name=None):
            markup+=f'<tr><td>{pos}</td><td>{h(key)}</td><td>{h(vendor)}</td><td>{h(color)}</td><td><div class="rail"><i style="width:{count/peak*100:.4f}%"></i></div></td><td>{count:,}</td><td>{h(latest)}</td></tr>'
        markup+='</tbody></table></div>'
    return markup+'</div>'

GROUP_RANK='Color Rank'
def supplier_colors(a):
    valid=a[VENDOR].ne(UNKNOWN) & a[COLOR].isin(set(C.values())-{C['Y']})
    d=a.loc[valid].sort_values([VENDOR,COLOR,N,MONTHS,CODE],ascending=[True,True,False,False,True]).copy()
    d[GROUP_RANK]=d.groupby([VENDOR,COLOR]).cumcount()+1
    return d.loc[d[GROUP_RANK]<=3,[VENDOR,COLOR,GROUP_RANK,CODE,RESIN,N,'Last Production Date']],a.loc[~valid].copy()

def color_panel(d,missing):
    html="""<style>
    .sg9{background:#fff;color:#19384d;font:14px/1.35 Arial,sans-serif;margin:16px 0;overflow-x:auto}
    .sg9 p{font-size:13px;color:#475b70;padding:6px 4px;margin:0;break-after:avoid}
    .sg9 table{width:100%;table-layout:fixed;min-width:650px;border-collapse:collapse;margin:0 0 18px;font:inherit}
    .sg9 thead{display:table-header-group}.sg9 th,.sg9 td{text-align:left;padding:6px 5px;border-bottom:1px solid #dae4e9;overflow-wrap:anywhere}
    .sg9 thead tr:first-child th{background:#1b435d;color:white;font-size:16px;padding:8px}
    .sg9 thead tr:last-child th{background:#e4f0f3;color:#21445b;font-weight:bold}
    .sg9 tbody{break-inside:avoid;page-break-inside:avoid}
    .sg9 tbody:nth-of-type(even){background:#f4f8fa}
    .sg9 tbody th{color:#12655f;vertical-align:middle}.sg9 .v{text-align:right;font-weight:bold}
    .sg9 .rail{background:#deeaee}.sg9 .rail i{display:block;border-top:12px solid #147d79}
    @media print{.sg9{overflow:visible;font-size:9pt;margin:8px 0}
    .sg9 table{min-width:0;margin-bottom:12px}.sg9 th,.sg9 td{padding:4px 3px}
    .sg9 thead tr:first-child th{font-size:11pt;padding:5px}.sg9 p{font-size:9pt}}
    </style><div class="sg9"><p>Top 3 codes per supplier and color group by distinct domestic orders. Ties are sorted by active months, then by code. Bars use the same scale within each supplier.</p>"""
    if missing:
        html+=f'<p>Codes excluded from this section due to an unverified supplier or color group: {missing}.</p>'
    for supplier,group in d.groupby(VENDOR,sort=True):
        peak=group[N].max()
        html+=f"""<table><colgroup><col style="width:15%"><col style="width:7%"><col style="width:17%"><col style="width:10%"><col style="width:26%"><col style="width:8%"><col style="width:17%"></colgroup>
        <thead><tr><th colspan="7">{escape(supplier)} — Top 3 by Color Group</th></tr>
        <tr><th>Color Group</th><th>Rank</th><th>Topcoat Code</th><th>Resin</th><th colspan="2">Orders</th><th>Last Production Date</th></tr></thead>"""
        for color,rows in group.groupby(COLOR,sort=True):
            html+='<tbody>'
            for _,_,pos,key,resin,num,date in rows.itertuples(index=False,name=None):
                html+='<tr>'
                if pos==1:
                    html+=f'<th scope="rowgroup" rowspan="{len(rows)}">{escape(color)}</th>'
                shown='—' if pd.isna(date) else escape(str(date))
                html+=f'<td>{pos}</td><td>{escape(key)}</td><td>{escape(resin)}</td><td><div class="rail"><i style="width:{num/peak*100:.4f}%"></i></div></td><td class="v">{num:,}</td><td>{shown}</td></tr>'
            html+='</tbody>'
        html+='</table>'
    return html+'</div>'

def period_text(frame):
    dates=frame['_date'].dropna()
    if dates.empty:
        return 'No valid production dates'
    return f'{dates.min():%Y-%m-%d} to {dates.max():%Y-%m-%d}'

def report(x,scope):
    a=rank(x)

    h=lambda v:escape(str(v))
    last='Last Production Date'
    columns=['Overall Rank',VENDOR,POS,CODE,RESIN,COLOR,N,last]
    known=a.loc[a[VENDOR]!=UNKNOWN]
    def block(title,rows,overall=False):
        peak=max(1,int(rows[N].max()))
        chart=''.join(
            f'<tr><td>{h(key)}</td><td><div><i style="width:{100*count/peak:.4f}%"></i></div></td><td>{count:,}</td></tr>'
            for key,count in zip(rows[CODE],rows[N]))
        fields=columns if overall else [POS,CODE,RESIN,COLOR,N,last]
        widths=[10,21,10,15,10,11,8,15] if overall else [12,20,15,19,12,22]
        colgroup=''.join(f'<col style="width:{w}%">' for w in widths)
        names={CODE:'Topcoat Code'}
        head=''.join(f'<th>{h(names.get(c,c))}</th>' for c in fields)
        body=''.join('<tr>'+''.join('<td>'+('—' if pd.isna(v) else h(v))+'</td>' for v in row)+'</tr>'
                     for row in rows[fields].itertuples(index=False,name=None))
        return f"""<section><h2>{h(title)}</h2>
        <table class="bars" aria-label="Distinct domestic orders per code"><tbody>{chart}</tbody></table>
        <table class="data"><colgroup>{colgroup}</colgroup><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></section>"""
    html="""<!doctype html><html lang="en"><head><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Domestic orders by topcoat code</title>
    <style>
    *{box-sizing:border-box}body{margin:24px auto;padding:0 20px;max-width:1100px;color:#19384d;font:14px/1.3 Arial,sans-serif}
    h1{font-size:26px;border-bottom:3px solid #147d79;padding-bottom:10px;margin:0}
    p{color:#486478;margin:9px 0}strong{color:#076e68}h2{font-size:18px;margin:22px 0 10px}
    section{overflow-x:auto}table{width:100%;border-collapse:collapse;table-layout:fixed;min-width:720px;font-size:13px}
    .bars td{padding:3px 0}.bars td:first-child{width:18%}.bars td:last-child{width:8%;text-align:right;font-weight:bold}
    .bars div{background:#ecf2f5}.bars i{display:block;border-top:11px solid #147d79}
    .data{margin:14px 0 20px}.data th{background:#204962;color:white;text-align:left}
    .data td,.data th{padding:6px 5px;overflow-wrap:break-word;border-bottom:1px solid #dae5eb}
    .data tr:nth-child(even){background:#eef5f7}
    .data td:nth-last-child(2),.data th:nth-last-child(2){text-align:right}
    .data td:last-child{white-space:nowrap}.bars td:first-child{overflow-wrap:anywhere}

    @page{size:A4 portrait;margin:10mm}
    @media print{*{print-color-adjust:exact;-webkit-print-color-adjust:exact}
    body{margin:0;padding:0;font-size:10pt}h1{font-size:16pt;padding-bottom:4px}h2{font-size:12pt;margin:12px 0 6px}
    table{min-width:0;font-size:9pt}.bars td{padding:1px 0}.bars i{border-width:8px}
    .data{margin:9px 0}.data td,.data th{padding:2px 3px}
    section{overflow:visible}tr,h2{break-inside:avoid}h2{break-after:avoid}
    }
    </style></head><body><h1>Domestic orders by topcoat code</h1>"""
    resin=x[RESIN].unique()
    if len(resin)!=1:
        raise ValueError('Select one resin system per report.')
    html+=f'<p><strong>Resin System: {h(resin[0])} &nbsp; / &nbsp; Analysis Period: {period_text(x)}</strong></p>'
    missing=int(x['_date'].isna().sum())
    if missing:
        html+=f'<p>{missing:,} undated rows included in overall counts only where applicable. Annual rankings use dated records only.</p>'
    html+=f'<p>{h(scope)}</p><strong>{x[ORDER].nunique():,} domestic orders &nbsp; / &nbsp; {len(a):,} codes &nbsp; / &nbsp; {known[VENDOR].nunique()} identified suppliers</strong>'
    html+=block(f'Top {min(20,len(a))} topcoat codes by order count',a.head(20),True)
    leaders,unverified=supplier_colors(a)
    html+=color_panel(leaders,len(unverified))
    html+=annual_chart(annual_top5(x))
    return (html+'</body></html>').encode('utf-8')

def main():
    st.set_page_config(page_title='CCL Domestic Orders',layout='wide')
    st.title('Domestic Orders by Topcoat Code')
    st.caption('Only orders starting with D are included. Each order and topcoat code pair counts once across all uploaded lines.')
    frames=[]
    for i,col in enumerate(st.columns(3),1):
        line='CCL'+str(i)
        with col:
            file=st.file_uploader('Merged Data - '+line,type=['xlsx','xlsm','xls','csv'],key=line)
            if file:
                try:
                    with st.spinner('Reading '+line):
                        sheets=read_file(file.name,file.getvalue())
                    selected=st.multiselect('Select sheets for '+line,list(sheets),default=list(sheets)[:1]) if len(sheets)>1 else list(sheets)
                    for name in selected:
                        frames.append(sheets[name].assign(CCL=line,Sheet=name))
                except Exception as err:
                    st.error(str(err))
                    st.stop()
    with st.expander('Topcoat code settings'):
        positions=POSITIONS
        st.caption('Count from the left. Supplier = 2, resin = 3, color group = 7. Section 7.2.6 lists Y under both Yellow and Gray.')

        test=st.text_input('Test a topcoat code','PS2G13WDY').strip().upper()
        for col,field,m,i in zip(st.columns(3),[VENDOR,RESIN,COLOR],[V,R,C],positions):
            key=test[i-1:i]
            col.caption(f'{field} (position {i})')
            col.write(f'{key or "—"} · {m.get(key,UNKNOWN)}')
    if not frames:
        st.info('Upload at least one file containing ORDER_NUMBER and TOPPAINT_NO. If multiple sheets match, select the sheets to combine.')
        return
    raw=pd.concat(frames,ignore_index=True)
    scope=['Uploads: '+', '.join(raw[LINE].unique())]
    raw['DUMMY_CODE']=raw['DUMMY_CODE'].str.replace(r'^([01])\.0+$',r'\1',regex=True).replace('', '[BLANK]')
    values=sorted(raw.loc[raw[ORDER].str.startswith('D'),'DUMMY_CODE'].unique())
    defaults=[v for v in values if v in {'Y','YES','TRUE','1','DUMMY'} or v.startswith('DUMMY ')]
    unknown=set(values)-set(defaults)-{'[BLANK]','0','N','NO','FALSE','NORMAL'}
    with st.expander('Dummy order rules',expanded=bool(unknown)):
        st.caption('A matching DUMMY_CODE on any row excludes the entire domestic order across all uploads. Verify the codes used by your plant.')
        flags=st.multiselect('DUMMY_CODE values to exclude',values,default=defaults)
        if '[MISSING COLUMN]' in values:
            st.warning('A source has no DUMMY_CODE column. Its dummy status cannot be verified.')
        if unknown-set(flags):
            if not st.checkbox('Keep the remaining unrecognized codes as regular orders',key='verify_'+repr((values,flags))):
                st.info('Select the dummy values above or confirm the remaining values before analysis.')
                st.stop()
    raw,excluded=remove_dummy(raw,flags)
    st.caption(f'Dummy orders excluded across all uploads before filtering: {excluded:,}')
    if raw.empty:
        st.warning('No records remain after dummy exclusions.')
        return
    dayfirst=st.sidebar.radio('Date format in source files',['DD/MM/YYYY','MM/DD/YYYY'],horizontal=True)== 'DD/MM/YYYY'
    raw['_date']=production_dates(raw[DATE],dayfirst)
    raw=decode(raw,positions)
    valid=raw.loc[raw[TYPE].eq(D),'_date'].dropna()
    if valid.empty:
        st.warning('No valid production dates for domestic orders. Order counts are available, but active months cannot be determined.')
    else:
        st.sidebar.caption(f"Production dates from {valid.min():%d %b %Y} to {valid.max():%d %b %Y}")
        if st.sidebar.checkbox('Filter by production date'):
            dates=st.sidebar.date_input('Production date range',value=(valid.min().date(),valid.max().date()),format='DD/MM/YYYY')
            if len(dates)!=2:
                st.info('Select both a start date and an end date.')
                st.stop()
            scope.append(f"Selected range: {dates[0]} to {dates[1]}")
            raw=raw[raw['_date'].between(pd.Timestamp(dates[0]),pd.Timestamp(dates[1]))]
            st.caption('The date filter excludes rows without a valid production date.')
    with st.sidebar:
        st.header('Filters')
        x=raw[raw[TYPE].eq(D)&raw[CODE].ne('')]
        annual=annual_top5(x)
        for c in [VENDOR,RESIN,COLOR]:
            chosen=st.multiselect(c,sorted(x[c].unique()),placeholder='All')
            if chosen:
                if c!=RESIN:
                    scope.append(c+": "+", ".join(chosen))
                x=x[x[c].isin(chosen)]
        top=st.slider('Top codes to display',1,30,10)
    with st.expander('Check input data by line',expanded=x.empty):
        st.caption('Counts are shown before paint filters. An order can appear on more than one line.')
        st.dataframe(raw.groupby([LINE,TYPE]).agg(**{'Rows':(ORDER,'size'),'Distinct Orders':(ORDER,lambda a:a[a.ne('')].nunique())}).reset_index(),hide_index=True)
        domestic=raw[raw[TYPE].eq(D)]
        st.dataframe(domestic.groupby([LINE,'LINE'],dropna=False).size().rename('Domestic Rows').reset_index(),hide_index=True)
        st.write(f"{domestic['_date'].isna().sum()} domestic rows have missing or invalid production dates.")
        missing=domestic[CODE].eq('')
        st.write(f'{missing.sum()} domestic rows excluded due to missing topcoat codes. Unrecognized codes remain in the overall ranking.')
        issues=domestic[missing|domestic[COLOR].eq(C["Y"])|domestic[[VENDOR,RESIN,COLOR]].eq(UNKNOWN).any(axis=1)]
        if len(issues):
            st.dataframe(issues.head(100),hide_index=True)
            export(issues,'rows for review','review')
    if x.empty:
        st.warning('No domestic orders with a topcoat code match the filters.')
        return
    count_y=x.loc[x[COLOR].eq(C["Y"]),CODE].nunique()
    if count_y:
        st.warning(f'{count_y} distinct codes have Y in position 7. These remain in the rankings under Review Y (Yellow / Gray).')
    a=rank(x)
    known=a[a[VENDOR].ne(UNKNOWN)]
    for col,t,n in zip(st.columns(4),['Domestic Orders','Topcoat Codes','Identified Suppliers','Codes with 2+ Orders'],[x[ORDER].nunique(),len(a),known[VENDOR].nunique(),(a[N]>=2).sum()]):
        col.metric(t,f'{n:,}')
    st.caption('Supplier share is the percentage of a supplier’s distinct orders that include each code after filtering. An order can include multiple codes, so shares may total more than 100%.')
    one,year_tab,two,three=st.tabs(['Overall Ranking','Annual Top 5','Top 3 by Supplier & Color','Order Details'])
    with one:
        minimum=st.number_input('Minimum orders per code',1,value=2,step=1)
        months=st.number_input('Minimum active months',0,value=0,step=1,disabled=valid.empty)
        st.caption('Each order counts in its earliest production month for that code within the filtered period. Orders without dates do not add active months. Set the minimum to 0 to ignore this filter.')
        b=a[(a[N]>=minimum)&(a[MONTHS]>=months)]
        st.write(f'Matching codes: {len(b)}. The table includes all ties.')
        plot(b.head(top))
        st.dataframe(b,hide_index=True,width='stretch')
        export(b,'shortlist','shortlist')
        export(a,'full ranking','ranking')
    with year_tab:
        st.html(annual_chart(annual))
        if not annual.empty:
            export(annual,'annual top 5','annual_top5')
    with two:
        leaders,unverified=supplier_colors(a)
        if not leaders.empty:
            export(leaders,'top 3 by supplier and color','supplier_color_top3')
            st.html(color_panel(leaders,len(unverified)))
        else:
            st.info('No verified supplier and color combinations match the filters.')
        if len(unverified):
            with st.expander('Review unclassified codes'):
                st.dataframe(unverified[[VENDOR,COLOR,CODE,RESIN,N]],hide_index=True,width='stretch')
    with three:
        code=st.selectbox('Topcoat code',a[CODE].tolist())
        detail=x[x[CODE]==code]
        first=detail.groupby(ORDER)['_date'].min().dropna().dt.strftime('%Y-%m')
        if len(first):
            trend=first.value_counts().sort_index().rename_axis('Production Month').rename(N).reset_index()
            st.write('Orders by first production month in the selected period')
            st.altair_chart(alt.Chart(trend).mark_bar(color='#147D79').encode(x='Production Month:O',y=alt.Y(N+':Q',axis=alt.Axis(tickMinStep=1)),tooltip=['Production Month',N]),width='stretch')
        orders=detail[[ORDER,CODE,LINE,'LINE',DATE,'OUTPUT_COIL_NO','ORDER_CUSTOMER','CUSTOMER_NAME_ABBR','Source_File','Sheet']].drop_duplicates().sort_values(ORDER)
        st.write(f'Distinct orders: {orders[ORDER].nunique()}. Each source is listed separately so you can check for duplicates.')
        st.dataframe(orders,hide_index=True,width='stretch')
        export(orders,'orders for this code','orders')
    st.divider()
    st.subheader('Export Report')
    available=sorted(x[RESIN].unique(),key=lambda name:(name==UNKNOWN,name))
    resin=st.selectbox('Report resin system',available)
    selected=x.loc[x[RESIN].eq(resin)].copy()
    st.caption(f'Analysis Period: {period_text(selected)}  |  {selected[ORDER].nunique():,} orders  |  {selected[CODE].nunique():,} codes')
    st.caption('One resin per report. All three rankings use the selected resin and sidebar filters. The analysis period covers the earliest and latest valid production dates.')
    if resin==UNKNOWN:
        st.warning('These codes have no recognized resin. This report is for review.')
    if st.checkbox('Prepare report'):
        data=report(selected,' | '.join(scope))
        name='Domestic_Topcoat_'+resin+'_'+period_text(selected).replace(' ','_')+'.html'
        st.download_button('Download Report',data,name,'text/html')
if __name__=='__main__':
    main()
