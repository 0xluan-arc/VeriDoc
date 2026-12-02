from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.agents.schemas.models import DocumentCategory


@dataclass(frozen=True)
class FieldSpec:
    key: str
    label: str
    field_type: Literal["text", "currency", "date", "number", "tax_id", "list", "status"] = "text"
    required: bool = False
    description: str = ""


SCHEMA_REGISTRY: dict[DocumentCategory, list[FieldSpec]] = {
    # Pack 1: Kế toán & Vận hành
    DocumentCategory.INVOICE: [
        FieldSpec("document_number", "Số hóa đơn", "text", True, "Mã/số hóa đơn (VD: HD-2026-0042)"),
        FieldSpec("issue_date", "Ngày lập", "date", True, "Ngày xuất hóa đơn (YYYY-MM-DD hoặc DD/MM/YYYY)"),
        FieldSpec("po_reference", "Số đơn đặt hàng (PO)", "text", False, "Mã PO tham chiếu nếu có"),
        FieldSpec("seller_name", "Bên bán", "text", True, "Tên công ty xuất hóa đơn"),
        FieldSpec("seller_tax_id", "MST Bên bán", "tax_id", True, "Mã số thuế 10 hoặc 13 chữ số"),
        FieldSpec("buyer_name", "Bên mua", "text", True, "Tên công ty mua hàng"),
        FieldSpec("buyer_tax_id", "MST Bên mua", "tax_id", False, "Mã số thuế bên mua"),
        FieldSpec("subtotal", "Tiền hàng chưa thuế", "currency", True, "Tổng tiền trước thuế VAT"),
        FieldSpec("vat_rate", "Thuế suất VAT (%)", "number", False, "Phần trăm thuế GTGT (VD: 8 hoặc 10)"),
        FieldSpec("vat_amount", "Tiền thuế VAT", "currency", True, "Số tiền thuế GTGT"),
        FieldSpec("total_amount", "Tổng tiền thanh toán", "currency", True, "Tổng cộng tiền thanh toán đã gồm VAT"),
        FieldSpec("currency", "Đơn vị tiền tệ", "text", False, "VND / USD"),
        FieldSpec("payment_due_date", "Hạn thanh toán", "date", False, "Ngày đến hạn thanh toán"),
    ],
    DocumentCategory.PURCHASE_ORDER: [
        FieldSpec("document_number", "Số đơn đặt hàng (PO)", "text", True, "Mã đơn đặt hàng"),
        FieldSpec("issue_date", "Ngày đặt hàng", "date", True, "Ngày lập PO"),
        FieldSpec("buyer_name", "Đơn vị đặt hàng", "text", True, "Tên bên mua"),
        FieldSpec("seller_name", "Nhà cung cấp", "text", True, "Tên bên bán / NCC"),
        FieldSpec("seller_tax_id", "MST Nhà cung cấp", "tax_id", False, "Mã số thuế NCC"),
        FieldSpec("delivery_date", "Ngày giao dự kiến", "date", False, "Hạn giao hàng"),
        FieldSpec("subtotal", "Giá trị chưa thuế", "currency", True, "Tổng tiền trước thuế"),
        FieldSpec("vat_amount", "Thuế VAT", "currency", False, "Tiền thuế GTGT"),
        FieldSpec("total_amount", "Tổng giá trị PO", "currency", True, "Tổng tiền đơn đặt hàng"),
        FieldSpec("approved_signer", "Người phê duyệt PO", "text", False, "Chức danh / tên người ký duyệt"),
    ],
    DocumentCategory.DELIVERY_NOTE: [
        FieldSpec("document_number", "Số biên bản giao nhận", "text", True, "Mã biên bản"),
        FieldSpec("issue_date", "Ngày giao nhận", "date", True, "Ngày bàn giao hàng hóa"),
        FieldSpec("po_reference", "Tham chiếu PO", "text", True, "Số PO liên quan"),
        FieldSpec("seller_name", "Bên giao hàng", "text", True, "Tên đơn vị giao"),
        FieldSpec("buyer_name", "Bên nhận hàng", "text", True, "Tên đơn vị nhận"),
        FieldSpec("total_quantity", "Tổng số lượng thực nhận", "number", True, "Tổng số lượng hàng giao"),
        FieldSpec("condition_status", "Tình trạng hàng hóa", "status", True, "Đạt / Nguyên vẹn / Thiếu / Hỏng"),
        FieldSpec("receiver_signature", "Xác nhận bên nhận", "text", True, "Tên người ký nhận"),
    ],
    # Pack 2: Pháp lý & Doanh nghiệp
    DocumentCategory.CONTRACT: [
        FieldSpec("document_number", "Số hợp đồng", "text", True, "Mã số hợp đồng"),
        FieldSpec("issue_date", "Ngày ký", "date", True, "Ngày ký hợp đồng"),
        FieldSpec("effective_date", "Ngày hiệu lực", "date", False, "Ngày bắt đầu hiệu lực"),
        FieldSpec("expiry_date", "Ngày hết hạn", "date", False, "Ngày kết thúc hợp đồng"),
        FieldSpec("party_a", "Bên A (Bên thuê/mua)", "text", True, "Tên pháp nhân Bên A"),
        FieldSpec("party_b", "Bên B (Bên cung cấp)", "text", True, "Tên pháp nhân Bên B"),
        FieldSpec("contract_value", "Giá trị hợp đồng", "currency", True, "Tổng giá trị hợp đồng"),
        FieldSpec("payment_terms", "Điều khoản thanh toán", "text", True, "Tóm tắt tiến độ/hạn thanh toán"),
        FieldSpec("penalty_clause", "Điều khoản phạt vi phạm", "text", False, "Mức phạt chậm tiến độ hoặc vi phạm"),
        FieldSpec("confidentiality_clause", "Điều khoản bảo mật (NDA)", "status", False, "Có / Không"),
    ],
    DocumentCategory.ADDENDUM: [
        FieldSpec("document_number", "Số phụ lục", "text", True, "Mã phụ lục"),
        FieldSpec("parent_contract", "Hợp đồng gốc", "text", True, "Số hợp đồng được sửa đổi"),
        FieldSpec("issue_date", "Ngày ký phụ lục", "date", True, "Ngày ký"),
        FieldSpec("party_a", "Bên A", "text", True, "Bên A"),
        FieldSpec("party_b", "Bên B", "text", True, "Bên B"),
        FieldSpec("adjusted_value", "Giá trị điều chỉnh", "currency", False, "Giá trị tăng/giảm hoặc giá trị mới"),
        FieldSpec("change_summary", "Nội dung sửa đổi chính", "text", True, "Tóm tắt các điểm thay đổi"),
    ],
    DocumentCategory.INTERNAL_POLICY: [
        FieldSpec("document_number", "Mã quy định / Chính sách", "text", True, "Mã văn bản chính sách"),
        FieldSpec("title", "Tên chính sách", "text", True, "Tiêu đề văn bản"),
        FieldSpec("effective_date", "Ngày hiệu lực", "date", True, "Ngày áp dụng"),
        FieldSpec("owner_department", "Bộ phận ban hành", "text", False, "Phòng ban chịu trách nhiệm"),
        FieldSpec("approval_threshold", "Hạn mức phê duyệt", "currency", False, "Ngưỡng giá trị cần duyệt cấp cao"),
        FieldSpec("mandatory_clauses", "Điều khoản bắt buộc", "list", False, "Các điều khoản bắt buộc phải có"),
        FieldSpec("sla_days", "Thời hạn xử lý chuẩn (ngày)", "number", False, "SLA theo chính sách"),
    ],
    # Pack 3: CSKH & Xử lý hồ sơ
    DocumentCategory.CUSTOMER_CASE: [
        FieldSpec("case_number", "Mã hồ sơ / Yêu cầu", "text", True, "Mã ticket / hồ sơ"),
        FieldSpec("issue_date", "Ngày tiếp nhận", "date", True, "Ngày gửi yêu cầu"),
        FieldSpec("customer_name", "Tên khách hàng", "text", True, "Họ tên hoặc doanh nghiệp"),
        FieldSpec("order_reference", "Mã đơn hàng / Hợp đồng", "text", True, "Mã giao dịch liên quan"),
        FieldSpec("request_type", "Loại yêu cầu", "text", True, "Hoàn tiền / Bảo hành / Đổi trả / Hỗ trợ"),
        FieldSpec("claimed_amount", "Số tiền yêu cầu", "currency", False, "Giá trị hoàn trả/bồi thường"),
        FieldSpec("days_since_purchase", "Số ngày kể từ khi mua", "number", False, "Khoảng cách ngày mua đến lúc yêu cầu"),
        FieldSpec("evidence_attached", "Chứng từ đính kèm", "status", False, "Đủ / Thiếu"),
    ],
    DocumentCategory.COMPLAINT: [
        FieldSpec("case_number", "Mã khiếu nại", "text", True, "Mã đơn khiếu nại"),
        FieldSpec("issue_date", "Ngày khiếu nại", "date", True, "Ngày ghi nhận"),
        FieldSpec("customer_name", "Khách hàng", "text", True, "Tên khách hàng"),
        FieldSpec("order_reference", "Mã giao dịch", "text", True, "Mã đơn hàng / hóa đơn"),
        FieldSpec("issue_summary", "Nội dung khiếu nại", "text", True, "Mô tả vấn đề chính"),
        FieldSpec("claimed_amount", "Giá trị yêu cầu bồi hoàn", "currency", False, "Số tiền yêu cầu"),
        FieldSpec("days_since_purchase", "Số ngày sau giao hàng", "number", False, "Số ngày kể từ ngày nhận hàng"),
        FieldSpec("evidence_attached", "Chứng từ đính kèm", "status", False, "Đủ / Thiếu"),
        FieldSpec("urgency", "Mức độ ưu tiên", "status", False, "Cao / Trung bình / Thấp"),
    ],
    DocumentCategory.SERVICE_POLICY: [
        FieldSpec("document_number", "Mã chính sách dịch vụ", "text", True, "Mã quy định CSKH"),
        FieldSpec("title", "Tên quy định", "text", True, "Tiêu đề"),
        FieldSpec("effective_date", "Ngày áp dụng", "date", False, "Ngày hiệu lực"),
        FieldSpec("refund_window_days", "Thời hạn đổi trả/hoàn tiền (ngày)", "number", True, "Số ngày tối đa chấp nhận hoàn trả"),
        FieldSpec("max_auto_refund", "Hạn mức hoàn tiền tự động", "currency", True, "Giá trị tối đa duyệt nhanh"),
        FieldSpec("required_evidence", "Chứng từ bắt buộc", "list", False, "Hóa đơn, ảnh sản phẩm, biên bản..."),
    ],
    DocumentCategory.GENERAL: [
        FieldSpec("title", "Tiêu đề tài liệu", "text", True, "Tên hoặc chủ đề chính"),
        FieldSpec("issue_date", "Ngày ban hành", "date", False, "Ngày trên tài liệu"),
        FieldSpec("organization", "Đơn vị phát hành", "text", False, "Tổ chức/cá nhân liên quan"),
        FieldSpec("key_amount", "Giá trị tài chính chính", "currency", False, "Số tiền quan trọng nếu có"),
        FieldSpec("key_summary", "Tóm tắt nội dung", "text", True, "Tóm lược ngắn gọn"),
    ],
}


def get_schema_for_category(category: DocumentCategory) -> list[FieldSpec]:
    return SCHEMA_REGISTRY.get(category, SCHEMA_REGISTRY[DocumentCategory.GENERAL])
