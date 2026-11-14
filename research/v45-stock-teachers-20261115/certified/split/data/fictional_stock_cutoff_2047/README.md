# Cửa hàng hư cấu dùng để kiểm chứng sổ lô

## File
- `Allocations.csv`
- `Conversions.csv`
- `Imports.csv`
- `Lots.csv`
- `Products.csv`
- `Sales.csv`

## Cột trong `Allocations.csv`
- **lot_id**: Mã lô
- **order_id**: Mã đơn hàng
- **qty**: Số lượng (đơn vị cơ bản)
- **returned_at**: Ngày khách trả lại
- **returned_qty**: Số lượng khách trả lại (đơn vị cơ bản)

## Cột trong `Conversions.csv`
- **base_unit**: Đơn vị cơ bản
- **big_unit**: Đơn vị lớn
- **factor**: Số đơn vị cơ bản trong một đơn vị lớn
- **item_id**: Mã hàng

## Cột trong `Imports.csv`
- **import_id**: Mã phiếu nhập
- **imported_at**: Ngày nhập

## Cột trong `Lots.csv`
- **expiry**: Hạn sử dụng
- **import_id**: Mã phiếu nhập
- **item_id**: Mã hàng
- **lot_id**: Mã lô
- **qty**: Số lượng (đơn vị cơ bản)

## Cột trong `Products.csv`
- **base_unit**: Đơn vị cơ bản
- **item_id**: Mã hàng
- **item_name**: Tên hàng

## Cột trong `Sales.csv`
- **amount**: Thành tiền dòng hàng
- **item_id**: Mã hàng
- **item_name**: Tên hàng
- **order_id**: Mã đơn hàng
- **ordered_at**: Ngày bán
- **qty**: Số lượng (đơn vị cơ bản)
- **status_raw**: Trạng thái đơn hàng
- **unit**: Đơn vị của dòng

## Quy ước
- Dữ liệu có đến hết 30/06/2047.
- Mỗi dòng nhập là một lô, mã lô không trùng. Mỗi lô bắt đầu từ phiếu nhập đã ghi. Hàng khách trả về lại lô đã bán.
- Đây là toàn bộ danh mục, lô nhập và phân bổ bán được ghi trong sổ; không khai báo điều chỉnh, tiêu hủy hoặc số dư mở sổ ngoài các lô này.
- Các số lượng nhập, bán phân bổ và trả hàng đều theo đơn vị cơ bản. Đơn hủy không lấy hàng từ lô.
