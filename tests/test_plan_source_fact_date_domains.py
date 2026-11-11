"""Native fictional source certificates for date-only coverage and literal domains."""
import datetime as dt
import pytest
from openpyxl.cell.cell import ERROR_CODES
from src.plan import source_facts as P

README='''# Fictional ledger
## Cột trong `ledger.csv`
- **Mã đơn**: mã đơn
- **Tên khách**: tên khách
- **Thành tiền**: thành tiền sau giảm
'''
ROW={'Mã đơn':'F001','Tên khách':'Orion','Thành tiền':125}
@pytest.fixture
def world(tiny_source):
    serial=0
    def make(rows,readme=README):
        nonlocal serial
        serial+=1
        return tiny_source(f'fictional_date_domain_{serial}','ledger.csv',rows,readme)
    return make


def cert(db,readme=README,question='Khách nữ mua bao nhiêu tiền?',fact='customer_gender',profile=None):
 return P.verify_source_fact(question,fact,db_path=db,readme_text=readme,profile=profile or {})

@pytest.mark.parametrize('dates',[['17.02.2057','18.02.2057'],['17 thg 2 2057','18 thg 2 2057'],['2057-2-17','2057-2-18']])
def test_native_lexically_date_only_closed_inventory_can_prove_missing_order_time(world,dates):
 readme=README+'- **Ngày bán**: ngày bán\n';db=world([{**ROW,'Mã đơn':f'F{i:03d}','Ngày bán':d} for i,d in enumerate(dates,1)],readme)
 result=cert(db,readme,'Khách thường mua lúc mấy giờ?','order_time');assert result['decision']=='absent',result
 assert any(e['source']=='closed_date_only_domain' and e['validated_nonblank']==2 for e in result['source_evidence'])

@pytest.mark.parametrize('dates',[['2057-02-17','2057-02-18'],['2057-02-17 00:00:00','2057-02-18 00:00:00'],['2057-02-17','2057-02-18 00:00:00'],['45001','45001.5'],['17.02.2057','18.02.2057 00:00:00'],['31.02.2057','17.02.2057'],['17.02.2057; auxiliary text','18.02.2057']])
def test_midnight_normalization_serials_mixed_and_invalid_values_remain_unknown(world,dates):
 readme=README+'- **Ngày bán**: ngày bán\n';db=world([{**ROW,'Mã đơn':f'F{i:03d}','Ngày bán':d} for i,d in enumerate(dates,1)],readme)
 assert cert(db,readme,'Khách thường mua lúc mấy giờ?','order_time')['decision']=='unknown'

@pytest.mark.parametrize('extra,description',[({'aux':'other usable information'},''),({},'- **Tên khách**: tên khách và thông tin khác, ghi chung\n'),({},'\n## Cột trong `missing.csv`\n- **Giới tính**: giới tính khách hàng\n')])
def test_date_only_does_not_bypass_other_global_inventory_or_readme_gates(world,extra,description):
 readme=README+'- **Ngày bán**: ngày bán\n'+description;db=world([{**ROW,'Ngày bán':'17.02.2057',**extra}],readme)
 assert cert(db,readme,'Khách thường mua lúc mấy giờ?','order_time')['decision']=='unknown'

def test_additional_created_datetime_prevents_new_date_only_closure(world):
 readme=README+'- **Ngày bán**: ngày bán\n- **created_at**: ngày tạo đơn\n';db=world([{**ROW,'Ngày bán':'17.02.2057','created_at':'2057-02-17 00:00:00'}],readme)
 assert cert(db,readme,'Khách thường mua lúc mấy giờ?','order_time')['decision']=='unknown'

def test_recorded_midnight_order_clock_overrides_absence(world):
 readme=README+'- **Ngày bán**: ngày bán\n- **Giờ**: giờ đặt đơn\n';db=world([{**ROW,'Ngày bán':'17.02.2057','Giờ':'00:00'}],readme)
 assert cert(db,readme,'Khách thường mua lúc mấy giờ?','order_time')['decision']=='present'

def test_date_only_standalone_still_requires_original_explicit_absence_contract(world):
 readme=README+'- **Ngày bán**: ngày bán\n';db=world([{**ROW,'Ngày bán':'17.02.2057'}],readme)
 assert cert(db,readme,'Giờ bán?','order_time')['decision']=='unknown'

@pytest.mark.parametrize('value,wanted',[(dt.date(2057,2,17),True),(dt.datetime(2057,2,17),False),('17.02.2057',True),('2057-2-17',True),('17 thg 2 2057',True),('17.02.2057 00:00:00',False),('2057-02-17T00:00:00Z',False),(45001,False),(True,False),('31.02.2057',False),('17.02.2057 extra',False)])
def test_date_only_value_has_strict_type_and_complete_lexical_boundaries(value,wanted):
 fn=getattr(P,'_date_only_value',None);assert callable(fn),'date-only proof helper missing';assert fn(value) is wanted

def test_all_standard_error_tokens_remain_literal_unknown_without_type_provenance(world):
 db=world([{**ROW,'Mã đơn':f'F{i:03d}','aux':token} for i,token in enumerate(ERROR_CODES,1)])
 result=cert(db);assert result['decision']=='unknown',result
 inventory=next(e for e in result['source_evidence'] if e['source']=='raw_inventory');assert inventory['nonblank']['aux']==len(ERROR_CODES)

@pytest.mark.parametrize('value',[0,False,'prefix '+ERROR_CODES[0],ERROR_CODES[0]+' suffix','"'+ERROR_CODES[1]+'"',ERROR_CODES[2].lower(),ERROR_CODES[3]+'?'])
def test_nonempty_unknown_values_are_never_silently_discarded(world,value):
 db=world([{**ROW,'aux':value}]);assert cert(db)['decision']=='unknown'

@pytest.mark.parametrize('value',[0,False,'recorded value',ERROR_CODES[0]])
def test_requested_field_any_retained_value_overrides_absence(world,value):
 readme=README+'- **Giới tính**: giới tính khách hàng\n';db=world([{**ROW,'Giới tính':value,'aux':ERROR_CODES[1]}],readme)
 assert cert(db,readme)['decision']=='present'

@pytest.mark.parametrize('value',[None,'','   '])
def test_blank_unknown_domain_does_not_hide_requested_fact(world,value):
 db=world([{**ROW,'aux':value}]);assert cert(db)['decision']=='absent'

def test_error_token_source_identity_is_preserved(world):
 readme=README+'- **Tên hàng**: tên hàng\n';db=world([{**ROW,'Tên hàng':ERROR_CODES[3]}],readme)
 meta=__import__('src.agent.data_layer',fromlist=['load_meta']).load_meta(db);mp=db.with_suffix('.meta.json');signature=(db.stat().st_mtime_ns,db.stat().st_size,mp.stat().st_mtime_ns,mp.stat().st_size)
 result=P._raw_inventory(str(db.resolve()),readme,signature)
 assert any(row[-1]==ERROR_CODES[3] for rows in result[4].values() for row in rows)

def test_source_error_and_unbound_question_remain_guarded(world):
 readme=README+'- **Ngày bán**: ngày bán\n';db=world([{**ROW,'Ngày bán':'17.02.2057'}],readme)
 assert cert(db,readme,'Khách thường mua lúc mấy giờ?','order_time',profile={'source_errors':['unreadable']})['decision']=='unknown'
 assert cert(db,readme,'Không cần giờ bán, cho biết doanh thu.','order_time')['decision']=='unbound'

def test_created_at_only_midnight_is_not_a_missing_order_clock(world):
 readme=README+'- **created_at**: ngày tạo đơn\n';db=world([{**ROW,'created_at':'2057-02-17 00:00:00'}],readme)
 result=cert(db,readme,'Khách thường mua lúc mấy giờ?','order_time');assert result['decision']=='unknown',result
