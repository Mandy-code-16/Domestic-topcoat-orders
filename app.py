"""Domestic topcoat orders. Run with streamlit run app.py."""
import io
import re
import pandas as pd
import streamlit as st
import altair as alt

V=dict(zip('STABCUNKVJLRQ',['Yungchi','AKZO NOBEL(Taiwan)','AKZO NOBEL','Beckers','Nan Pao','Quali Poly','Nippon','Kansai','Valspar','Valspar (SW)','KCC','Noroo','Paoqun']))
R=dict(zip('123456789AB','PU PE EPOXY PVC PVDF SMP AC WB IP PVB PVF'.split()))
C={k:v for keys,v in [('0','Clear'),('1R','Red'),('O2','Orange'),('Y3','Yellow'),('4G','Green'),('5L','Blue'),('V6','Violet'),('N7','Brown'),('THW8','White'),('AC9','Gray'),('B','Black'),('S','Silver'),('M','Metallic')] for k in keys}
ORDER,CODE='ORDER_NUMBER','TOPPAINT_NO'
LINE,TYPE,VENDOR,RESIN,COLOR='CCL','Loại đơn','Nhà cung ứng','Hệ sơn','Nhóm màu'
N,POS,SHARE='Số đơn','Hạng NCC','% đơn của NCC'
D='D · Nội địa'
UNKNOWN='Chưa xác định'

DATE='PRODUCTION_DATE'
MONTHS='Tháng SX có đơn mới trong kỳ'
FIELDS=[ORDER,CODE,DATE,'LINE','OUTPUT_COIL_NO','ORDER_CUSTOMER','CUSTOMER_NAME_ABBR','Source_File']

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
                raise ValueError('Có cột bắt buộc trùng tên.')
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
        raise ValueError('Không thấy ORDER_NUMBER và TOPPAINT_NO trên cùng một dòng trong 40 dòng đầu.')
    for df in result.values():
        df.columns=[next(k for k in FIELDS if norm(k)==norm(c)) for c in df.columns]
        for key in FIELDS:
            if key not in df:
                df[key]='' 
        for col in df:
            df[col]=df[col].fillna('').astype(str).str.strip()
            if col in [ORDER,CODE,'LINE']:
                df[col]=df[col].str.upper()
        df.drop(df.index[df[ORDER].eq('') & df[CODE].eq('')],inplace=True)
    return result

def decode(df,positions):
    x=df.copy()
    if '_date' not in x:
        x['_date']=production_dates(x[DATE])
    o=x[ORDER]
    x[TYPE]='Khác / thiếu mã đơn'
    for pattern,label in [('^D',D),('^P','P · Xuất khẩu'),('^W[0-9]','W + số · Tồn kho'),('^W[A-Z]','W + chữ · Sản xuất trước để xuất khẩu')]:
        x.loc[o.str.match(pattern),TYPE]=label
    for field,mapping,pos in zip([VENDOR,RESIN,COLOR],[V,R,C],positions):
        x[field]=x[CODE].str[pos-1].map(mapping).fillna(UNKNOWN)
    return x

def rank(x):
    pairs=x.drop_duplicates([ORDER,CODE])
    a=pairs.groupby([VENDOR,CODE,RESIN,COLOR]).size().rename(N).reset_index()
    a[POS]=a.groupby(VENDOR)[N].rank(method='dense',ascending=False).astype(int)
    a[SHARE]=(100*a[N]/a[VENDOR].map(pairs.groupby(VENDOR)[ORDER].nunique())).round(2)
    a['Hạng chung']=a[N].rank(method='dense',ascending=False).astype(int)
    first=x.groupby([CODE,ORDER])['_date'].min().reset_index()
    first['Tháng']=first['_date'].dt.strftime('%Y-%m')
    a[MONTHS]=a[CODE].map(first.groupby(CODE)['Tháng'].nunique())
    a['Đơn thiếu ngày']=a[CODE].map(first['_date'].isna().groupby(first[CODE]).sum())
    a['SX gần nhất']=a[CODE].map(x.groupby(CODE)['_date'].max()).dt.strftime('%Y-%m-%d')
    return a[['Hạng chung',VENDOR,POS,CODE,RESIN,COLOR,N,MONTHS,'Đơn thiếu ngày','SX gần nhất',SHARE]].sort_values([N,MONTHS,CODE],ascending=[False,False,True])

def export(df,label,key):
    clean=df.copy()
    for c in clean.select_dtypes(include=['object','string']):
        clean[c]=clean[c].astype(str).str.replace(r'^([=+@-])',r"'\1",regex=True)
    st.download_button('Tải '+label+' (.csv)',clean.to_csv(index=False).encode('utf-8-sig'),key+'.csv','text/csv',key=key)

def plot(a):
    if a.empty:
        st.info('Không có mã phù hợp.')
        return
    b=a.head(30)
    base=alt.Chart(b).encode(y=alt.Y(CODE+':N',sort=b[CODE].tolist(),title=None,axis=alt.Axis(labelLimit=210)),
        x=alt.X(N+':Q',scale=alt.Scale(domain=[0,max(b[N])*1.18]),axis=alt.Axis(tickMinStep=1,title='Số đơn nội địa')),
        tooltip=[alt.Tooltip(z,type='quantitative' if z in [N,SHARE] else 'nominal') for z in [CODE,VENDOR,RESIN,COLOR,N,SHARE]])
    st.altair_chart((base.mark_bar(color='#147D79',cornerRadiusEnd=4,size=17)+base.mark_text(align='left',dx=5).encode(text=alt.Text(N+':Q',format=',d'))).properties(height=max(105,len(b)*29)),width='stretch')

def main():
    st.set_page_config(page_title='CCL | Đơn nội địa',layout='wide')
    st.title('Mã sơn mặt theo đơn nội địa')
    st.caption('Chỉ tính đơn D. Mỗi cặp ORDER_NUMBER và TOPPAINT_NO được tính một lần trong phạm vi đã chọn, kể cả khi trùng giữa các dây chuyền.')
    frames=[]
    for i,col in enumerate(st.columns(3),1):
        line='CCL'+str(i)
        with col:
            file=st.file_uploader('Merged_Data '+line,type=['xlsx','xlsm','xls','csv'],key=line)
            if file:
                try:
                    with st.spinner('Đang đọc '+line):
                        sheets=read_file(file.name,file.getvalue())
                    selected=st.multiselect('Sheet '+line,list(sheets),default=list(sheets)[:1]) if len(sheets)>1 else list(sheets)
                    for name in selected:
                        frames.append(sheets[name].assign(CCL=line,Sheet=name))
                except Exception as err:
                    st.error(str(err))
                    st.stop()
    with st.expander('Quy tắc đọc TOPPAINT_NO'):
        positions=[col.number_input(label,1,30,i) for i,(col,label) in enumerate(zip(st.columns(3),[VENDOR,RESIN,COLOR]),2)]
        test=st.text_input('Kiểm tra mã','PS2G13WDY').strip().upper()
        st.write(' / '.join(m.get(test[i-1:i],UNKNOWN) for m,i in zip([V,R,C],positions)))
    if not frames:
        st.info('Tải lên ít nhất một file có ORDER_NUMBER và TOPPAINT_NO. Nếu có nhiều sheet hợp lệ, hãy chọn các sheet dữ liệu cần ghép.')
        return
    raw=pd.concat(frames,ignore_index=True)
    dayfirst=st.sidebar.radio('Ngày dạng 03/04/2026',['Ngày/tháng/năm','Tháng/ngày/năm'],horizontal=True)== 'Ngày/tháng/năm'
    raw['_date']=production_dates(raw[DATE],dayfirst)
    raw=decode(raw,positions)
    valid=raw.loc[raw[TYPE].eq(D),'_date'].dropna()
    if valid.empty:
        st.warning('Không đọc được ngày sản xuất của đơn D. Vẫn xếp hạng theo số đơn, chưa đánh giá được số tháng.')
    else:
        st.sidebar.caption(f"Ngày SX của đơn D từ {valid.min():%d/%m/%Y} đến {valid.max():%d/%m/%Y}")
        if st.sidebar.checkbox('Giới hạn ngày sản xuất'):
            dates=st.sidebar.date_input('Khoảng ngày',value=(valid.min().date(),valid.max().date()),format='DD/MM/YYYY')
            if len(dates)!=2:
                st.info('Chọn đủ ngày bắt đầu và kết thúc.')
                st.stop()
            raw=raw[raw['_date'].between(pd.Timestamp(dates[0]),pd.Timestamp(dates[1]))]
            st.caption('Khi giới hạn ngày, các dòng thiếu ngày hợp lệ bị loại.')
    with st.sidebar:
        st.header('Phạm vi phân tích')
        lines=st.multiselect(LINE,sorted(raw[LINE].unique()),default=sorted(raw[LINE].unique()))
        raw=raw[raw[LINE].isin(lines)]
        actual=sorted(set(raw['LINE'])-{''})
        if actual:
            chosen=st.multiselect('LINE ghi trong file',actual,placeholder='Tất cả')
            if chosen:
                raw=raw[raw['LINE'].isin(chosen)]
        x=raw[raw[TYPE].eq(D)&raw[CODE].ne('')]
        for c in [VENDOR,RESIN,COLOR]:
            chosen=st.multiselect(c,sorted(x[c].unique()),placeholder='Tất cả')
            if chosen:
                x=x[x[c].isin(chosen)]
        top=st.slider('Số mã trên biểu đồ',1,30,10)
    with st.expander('Đối chiếu dữ liệu đầu vào theo dây chuyền',expanded=x.empty):
        st.caption('Trước bộ lọc sơn. Số đơn giữa các dây chuyền có thể trùng.')
        st.dataframe(raw.groupby([LINE,TYPE]).agg(**{'Số dòng':(ORDER,'size'),'Số đơn có mã':(ORDER,lambda a:a[a.ne('')].nunique())}).reset_index(),hide_index=True)
        domestic=raw[raw[TYPE].eq(D)]
        st.dataframe(domestic.groupby([LINE,'LINE'],dropna=False).size().rename('Dòng nội địa').reset_index(),hide_index=True)
        st.write(f"{domestic['_date'].isna().sum()} dòng nội địa thiếu hoặc sai ngày sản xuất.")
        missing=domestic[CODE].eq('')
        st.write(f'{missing.sum()} dòng nội địa thiếu mã sơn bị loại. Các mã chưa giải mã được vẫn giữ trong bảng chung.')
        issues=domestic[missing|domestic[[VENDOR,RESIN,COLOR]].eq(UNKNOWN).any(axis=1)]
        if len(issues):
            st.dataframe(issues.head(100),hide_index=True)
            export(issues,'dòng cần kiểm tra','review')
    if x.empty:
        st.warning('Không có đơn D kèm mã sơn trong phạm vi đã chọn.')
        return
    a=rank(x)
    known=a[a[VENDOR].ne(UNKNOWN)]
    for col,t,n in zip(st.columns(4),['Đơn nội địa có mã sơn','Mã sơn','Nhà cung ứng đã nhận diện','Mã có từ 2 đơn'],[x[ORDER].nunique(),len(a),known[VENDOR].nunique(),(a[N]>=2).sum()]):
        col.metric(t,f'{n:,}')
    st.caption('% đơn của NCC = số đơn chứa mã / số đơn khác nhau của nhà cung ứng sau lọc. Một đơn có thể chứa nhiều mã, nên tổng tỷ lệ có thể vượt 100%.')
    one,two,three=st.tabs(['Xếp hạng chung','Đứng đầu từng nhà cung ứng','Tra cứu đơn hàng'])
    with one:
        minimum=st.number_input('Số đơn tối thiểu để chọn mã thường đặt',1,value=2,step=1)
        months=st.number_input('Số tháng tối thiểu có đơn được sản xuất lần đầu trong kỳ',0,value=0,step=1,disabled=valid.empty)
        st.caption('Mỗi cặp đơn và mã sơn được gán vào tháng sản xuất sớm nhất trong phạm vi lọc. Một đơn chạy qua nhiều tháng chỉ tính một lần. Đơn thiếu ngày không đóng góp vào số tháng. Đặt 0 để bỏ điều kiện tháng.')
        b=a[(a[N]>=minimum)&(a[MONTHS]>=months)]
        st.write(f'{len(b)} mã đạt ngưỡng {minimum} đơn và {months} tháng. Bảng giữ đầy đủ các mã đồng hạng.')
        plot(b.head(top))
        st.dataframe(b,hide_index=True,width='stretch')
        export(b,'danh sách đã chọn','shortlist')
        export(a,'toàn bộ xếp hạng','ranking')
    with two:
        leaders=known[known[POS]==1].sort_values([VENDOR,CODE])
        st.caption('Giữ mọi mã đồng hạng nhất, kể cả nhà cung ứng chỉ có một đơn. Ngưỡng của bảng chung không áp dụng tại đây.')
        if len(leaders):
            st.dataframe(leaders[[VENDOR,CODE,RESIN,COLOR,N,MONTHS,SHARE]],hide_index=True,width='stretch')
            export(leaders,'mã đứng đầu','leaders')
            vendor=st.selectbox('Xem chi tiết nhà cung ứng',sorted(leaders[VENDOR].unique()))
            detail=known[known[VENDOR]==vendor]
            plot(detail.head(top))
            st.dataframe(detail,hide_index=True,width='stretch')
        else:
            st.warning('Chưa nhận diện được nhà cung ứng. Kiểm tra vị trí ký tự.')
    with three:
        code=st.selectbox('Mã sơn',a[CODE].tolist())
        detail=x[x[CODE]==code]
        first=detail.groupby(ORDER)['_date'].min().dropna().dt.strftime('%Y-%m')
        if len(first):
            trend=first.value_counts().sort_index().rename_axis('Tháng SX').rename(N).reset_index()
            st.write('Số đơn theo tháng sản xuất đầu tiên trong kỳ')
            st.altair_chart(alt.Chart(trend).mark_bar(color='#147D79').encode(x='Tháng SX:O',y=alt.Y(N+':Q',axis=alt.Axis(tickMinStep=1)),tooltip=['Tháng SX',N]),width='stretch')
        orders=detail[[ORDER,CODE,LINE,'LINE',DATE,'OUTPUT_COIL_NO','ORDER_CUSTOMER','CUSTOMER_NAME_ABBR','Source_File','Sheet']].drop_duplicates().sort_values(ORDER)
        st.write(f'{orders[ORDER].nunique()} đơn khác nhau. Bảng hiển thị từng nguồn để đối chiếu trùng lặp.')
        st.dataframe(orders,hide_index=True,width='stretch')
        export(orders,'đơn theo mã','orders')
if __name__=='__main__':
    main()
