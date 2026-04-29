import streamlit as st
import pandas as pd
import numpy as np
from io import BytesIO

st.set_page_config(page_title="광고 리포트 통합 자동화", layout="wide")

FINAL_COLUMNS = [
    '일', '캠페인', '광고그룹', '소재', '디바이스',
    '노출', '클릭', '비용', '구매', '매출액', '회원가입', '친구추가'
]

KEY_COLUMNS = ['일', '캠페인', '광고그룹', '소재', '디바이스']
NUMERIC_COLUMNS = ['노출', '클릭', '비용', '구매', '매출액', '회원가입', '친구추가']


def clean_text(x):
    if pd.isna(x):
        return '-'
    x = str(x).replace('\n', '').replace('\r', '').replace('\t', '').strip()
    return x if x else '-'


def clean_key_columns(df):
    for col in KEY_COLUMNS:
        if col in df.columns:
            df[col] = df[col].apply(clean_text)
    return df


def to_number(series):
    return (
        series.astype(str)
        .str.replace(',', '', regex=False)
        .str.replace('₩', '', regex=False)
        .str.replace('원', '', regex=False)
        .str.strip()
        .replace(['', '-', 'nan', 'None'], '0')
        .astype(float)
    )


def normalize_device(x):
    if pd.isna(x):
        return '-'
    x = str(x).strip()

    if x in ['컴퓨터', 'PC', 'TV', 'desktop']:
        return 'PC'

    if x in ['모바일', 'MO', 'android_smartphone', 'ipad', 'iphone',
             'android_tablet', '알 수 없음', 'iOS', 'Android']:
        return 'MO'

    return x if x else '-'


def normalize_date(series):
    return pd.to_datetime(series, errors='coerce').dt.strftime('%Y-%m-%d')


def pick_col(df, candidates):
    for col in candidates:
        if col in df.columns:
            return col
    return None


def read_report_file(uploaded_file):
    filename = uploaded_file.name

    if filename.lower().endswith('.csv'):

        if '데일리리포트' in filename:
            return pd.read_csv(uploaded_file, encoding='utf-8-sig', sep=',', skiprows=1)

        if '휴롬_보고서' in filename:
            return pd.read_csv(uploaded_file, encoding='utf-16', sep='\t')

        if '메시지보고서' in filename:
            return pd.read_csv(uploaded_file, encoding='utf-8-sig', sep=',')

        encodings = ['utf-8-sig', 'cp949', 'euc-kr', 'utf-16']
        seps = [',', '\t']

        best_df = None
        best_score = 0

        for enc in encodings:
            for sep in seps:
                try:
                    uploaded_file.seek(0)
                    temp = pd.read_csv(uploaded_file, encoding=enc, sep=sep)
                    if len(temp.columns) > best_score:
                        best_score = len(temp.columns)
                        best_df = temp
                except Exception:
                    pass

        if best_df is not None:
            return best_df

        raise ValueError("CSV 파일을 읽지 못했습니다.")

    return pd.read_excel(uploaded_file)


def detect_platform(df):
    c = list(df.columns)

    if '전환 유형' in c or '전환유형' in c:
        return '네이버SA_전환'
    if '캠페인유형' in c and '총비용' in c and ('노출수' in c or '노출' in c):
        return '네이버SA_노클비'
    if '상품명' in c and '쇼핑몰 상품 ID' in c:
        return 'GFA_애드부스트'
    if '상품 ID' in c or ('상품' in c and '캠페인' in c):
        return 'GFA_애드부스트'
    if '광고 소재 이름' in c and '광고 그룹 이름' in c:
        return 'GFA_소재'
    if '광고 소재' in c and '광고 그룹' in c:
        return 'GFA_소재'
    if '공유 항목이 포함된 구매' in c:
        return '메타_협력'
    if '구매 전환값' in c and '광고 이름' in c:
        return '메타_일반'
    if '채널명' in c and '메시지명' in c:
        return '카카오_메시지'
    if '소재 이름' in c and '광고그룹 이름' in c:
        return '카카오_보고서'

    return '실패'


def transform(df, platform, fname):
    result = pd.DataFrame()

    if platform == '네이버SA_노클비':
        df = df.copy().ffill()

        device_col = pick_col(df, ['PC/모바일', 'PC/모바일 매체'])
        impression_col = pick_col(df, ['노출', '노출수'])
        click_col = pick_col(df, ['클릭', '클릭수'])

        result['일'] = normalize_date(df['일별'])
        result['캠페인'] = df['캠페인']
        result['광고그룹'] = df['광고그룹']
        result['소재'] = '-'
        result['디바이스'] = df[device_col].apply(normalize_device)
        result['노출'] = to_number(df[impression_col])
        result['클릭'] = to_number(df[click_col])
        result['비용'] = to_number(df['총비용']) / 1.1
        result['구매'] = 0
        result['매출액'] = 0
        result['회원가입'] = 0
        result['친구추가'] = 0

    elif platform == '네이버SA_전환':
        df = df.copy().ffill()

        conv_type_col = pick_col(df, ['전환유형', '전환 유형'])
        conv_count_col = pick_col(df, ['총 전환수'])
        conv_sales_col = pick_col(df, ['총 전환 매출액', '총 전환매출액(원)'])
        device_col = pick_col(df, ['PC/모바일', 'PC/모바일 매체'])

        df = df[df[conv_type_col].isin(['구매완료', '회원가입'])].copy()

        result['일'] = normalize_date(df['일별'])
        result['캠페인'] = df['캠페인']
        result['광고그룹'] = df['광고그룹']
        result['소재'] = '-'
        result['디바이스'] = df[device_col].apply(normalize_device)
        result['노출'] = 0
        result['클릭'] = 0
        result['비용'] = 0
        result['구매'] = np.where(df[conv_type_col] == '구매완료', to_number(df[conv_count_col]), 0)
        result['매출액'] = np.where(df[conv_type_col] == '구매완료', to_number(df[conv_sales_col]), 0)
        result['회원가입'] = np.where(df[conv_type_col] == '회원가입', to_number(df[conv_count_col]), 0)
        result['친구추가'] = 0

    elif platform == 'GFA_애드부스트':
        date_col = pick_col(df, ['일', '기간'])
        campaign_col = pick_col(df, ['캠페인', '캠페인 이름'])
        group_col = pick_col(df, ['상품', '상품명'])

        result['일'] = normalize_date(df[date_col])
        result['캠페인'] = df[campaign_col]
        result['광고그룹'] = df[group_col]
        result['소재'] = '-'
        result['디바이스'] = 'MO'
        result['노출'] = to_number(df['노출수'])
        result['클릭'] = to_number(df['클릭수'])
        result['비용'] = to_number(df['총비용']) / 1.1
        result['구매'] = to_number(df['구매완료 수'])
        result['매출액'] = to_number(df['구매완료 전환매출액'])
        result['회원가입'] = 0
        result['친구추가'] = 0

    elif platform == 'GFA_소재':
        date_col = pick_col(df, ['일', '기간'])
        campaign_col = pick_col(df, ['캠페인', '캠페인 이름'])
        group_col = pick_col(df, ['광고 그룹', '광고 그룹 이름'])
        creative_col = pick_col(df, ['광고 소재', '광고 소재 이름'])

        result['일'] = normalize_date(df[date_col])
        result['캠페인'] = df[campaign_col]
        result['광고그룹'] = df[group_col]
        result['소재'] = df[creative_col]
        result['디바이스'] = df['기기'].apply(normalize_device)
        result['노출'] = to_number(df['노출수'])
        result['클릭'] = to_number(df['클릭수'])
        result['비용'] = to_number(df['총비용']) / 1.1
        result['구매'] = to_number(df['구매완료 수'])
        result['매출액'] = to_number(df['구매완료 전환매출액'])
        result['회원가입'] = to_number(df['회원가입 수'])
        result['친구추가'] = 0

    elif platform == '메타_협력':
        result['일'] = normalize_date(df['일'])
        result['캠페인'] = df['캠페인 이름']
        result['광고그룹'] = df['광고 세트 이름']
        result['소재'] = df['광고 이름']
        result['디바이스'] = df['노출 기기'].apply(normalize_device)
        result['노출'] = to_number(df['노출'])
        result['클릭'] = to_number(df['클릭(전체)'])
        result['비용'] = to_number(df['지출 금액 (KRW)'])
        result['구매'] = to_number(df['공유 항목이 포함된 구매'])
        result['매출액'] = to_number(df['공유 항목의 구매 전환값'])
        result['회원가입'] = 0
        result['친구추가'] = 0

    elif platform == '메타_일반':
        result['일'] = normalize_date(df['일'])
        result['캠페인'] = df['캠페인 이름']
        result['광고그룹'] = df['광고 세트 이름']
        result['소재'] = df['광고 이름']
        result['디바이스'] = df['노출 기기'].apply(normalize_device)
        result['노출'] = to_number(df['노출'])
        result['클릭'] = to_number(df['클릭(전체)'])
        result['비용'] = to_number(df['지출 금액 (KRW)'])
        result['구매'] = to_number(df['구매'])
        result['매출액'] = to_number(df['구매 전환값'])
        result['회원가입'] = 0
        result['친구추가'] = 0

    elif platform == '카카오_메시지':
        result['일'] = normalize_date(df['일'])
        result['캠페인'] = df['채널명']
        result['광고그룹'] = df['메시지명']
        result['소재'] = '-'
        result['디바이스'] = 'MO'
        result['노출'] = to_number(df['열람수'])
        result['클릭'] = to_number(df['클릭수'])
        result['비용'] = to_number(df['비용'])
        result['구매'] = to_number(df['구매 (1일)'])
        result['매출액'] = to_number(df['구매금액 (1일)'])
        result['회원가입'] = to_number(df['가입완료 (1일)'])
        result['친구추가'] = to_number(df['친구 추가(1일)'])

    elif platform == '카카오_보고서':
        result['일'] = normalize_date(df['일'])
        result['캠페인'] = df['캠페인 이름']
        result['광고그룹'] = df['광고그룹 이름']
        result['소재'] = df['소재 이름']
        result['디바이스'] = df['디바이스'].apply(normalize_device)
        result['노출'] = to_number(df['노출수'])
        result['클릭'] = to_number(df['클릭수'])
        result['비용'] = to_number(df['비용'])
        result['구매'] = to_number(df['구매 (1일)'])
        result['매출액'] = to_number(df['구매금액 (1일)'])
        result['회원가입'] = to_number(df['회원가입 (1일)'])
        result['친구추가'] = to_number(df['친구 추가 수 (1일)'])

    else:
        return None

    for col in NUMERIC_COLUMNS:
        result[col] = pd.to_numeric(result[col], errors='coerce').fillna(0)

    result = clean_key_columns(result)
    result['플랫폼_구분'] = platform
    result['원본파일명'] = fname

    return result


def make_excel_bytes(df):
    output = BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        df.to_excel(writer, index=False, sheet_name='report')
    return output.getvalue()


st.title("광고 리포트 통합 자동화")
st.caption("네이버 SA / GFA / 메타 / 카카오 리포트를 통일 양식으로 자동 취합합니다.")

uploaded_files = st.file_uploader(
    "광고 리포트 파일을 업로드하세요",
    type=['csv', 'xlsx'],
    accept_multiple_files=True
)

if uploaded_files:
    if st.button("취합 실행", type="primary"):
        all_df = []
        fail = []
        platform_counts = {}

        with st.spinner("파일을 처리하는 중입니다..."):
            for uploaded_file in uploaded_files:
                fname = uploaded_file.name

                try:
                    df = read_report_file(uploaded_file)
                    df.columns = df.columns.astype(str).str.strip()

                    platform = detect_platform(df)

                    if platform == '실패':
                        fail.append(fname)
                        continue

                    t = transform(df, platform, fname)

                    if t is None or len(t) == 0:
                        fail.append(fname)
                        continue

                    all_df.append(t)
                    platform_counts[platform] = platform_counts.get(platform, 0) + len(t)

                except Exception:
                    fail.append(fname)

        if len(all_df) == 0:
            st.error("처리 가능한 파일이 없습니다.")
            st.write("실패 파일:", fail)

        else:
            check_df = pd.concat(all_df, ignore_index=True)
            check_df = clean_key_columns(check_df)

            final_df = check_df.groupby(
                KEY_COLUMNS,
                as_index=False
            )[NUMERIC_COLUMNS].sum()

            final_df = final_df[FINAL_COLUMNS]
            check_df = check_df[FINAL_COLUMNS + ['플랫폼_구분', '원본파일명']]

            final_df['비용'] = final_df['비용'].round(0)
            final_df['매출액'] = final_df['매출액'].round(0)
            check_df['비용'] = check_df['비용'].round(0)
            check_df['매출액'] = check_df['매출액'].round(0)

            st.success("처리 완료")

            col1, col2, col3, col4 = st.columns(4)
            col1.metric("업로드 파일 수", len(uploaded_files))
            col2.metric("정상 처리 파일 수", len(uploaded_files) - len(fail))
            col3.metric("실패 파일 수", len(fail))
            col4.metric("최종 합산 행 수", len(final_df))

            if fail:
                st.warning("실패 파일")
                st.write(fail)

            st.subheader("플랫폼별 처리 행 수")
            st.write(platform_counts)

            st.subheader("최종 결과 미리보기")
            st.dataframe(final_df.head(50), use_container_width=True)

            final_excel = make_excel_bytes(final_df)
            check_excel = make_excel_bytes(check_df)

            st.download_button(
                label="최종 리포트 다운로드",
                data=final_excel,
                file_name="final_ad_report.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )

            st.download_button(
                label="검수용 리포트 다운로드",
                data=check_excel,
                file_name="final_ad_report_check.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )