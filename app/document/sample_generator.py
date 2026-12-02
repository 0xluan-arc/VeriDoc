from __future__ import annotations

from pathlib import Path
import pymupdf as fitz

from app.config import SAMPLES_DIR, ensure_directories


SAMPLE_DOCS: list[tuple[str, str, list[str]]] = [
    (
        "01_DonDatHang_PO-2026-0088.pdf",
        "ĐƠN ĐẶT HÀNG (PURCHASE ORDER)",
        [
            "Số đơn đặt hàng: PO-2026-0088",
            "Ngày đặt hàng: 25/11/2026",
            "Đơn vị đặt hàng: Công ty Cổ phần Công nghệ Minh Anh",
            "Nhà cung cấp: Công ty TNHH Giải pháp Hạ tầng Sao Việt",
            "MST Nhà cung cấp: 0108765432",
            "Ngày giao dự kiến: 30/11/2026",
            "",
            "CHI TIẾT HÀNG HÓA / DỊCH VỤ ĐẶT MUA:",
            "1. Máy chủ xử lý dữ liệu nội bộ (SL: 02 bộ) — 80.000.000 VND",
            "2. Gói cài đặt & kiểm thử bảo mật hệ thống (SL: 01 gói) — 20.000.000 VND",
            "",
            "Giá trị chưa thuế: 100.000.000 VND",
            "Thuế VAT: 10.000.000 VND",
            "Tổng giá trị PO: 110.000.000 VND",
            "Đơn vị tiền tệ: VND",
            "Người phê duyệt: Nguyễn Quang Huy — Giám đốc Vận hành",
        ],
    ),
    (
        "02_HoaDonGTGT_HD-2026-0042.pdf",
        "HÓA ĐƠN GIÁ TRỊ GIA TĂNG (GTGT)",
        [
            "Số hóa đơn: HD-2026-0042",
            "Ngày lập: 01/12/2026",
            "Tham chiếu PO: PO-2026-0088",
            "Bên bán: Công ty TNHH Giải pháp Hạ tầng Sao Việt",
            "MST Bên bán: 0108765432",
            "Bên mua: Công ty Cổ phần Công nghệ Minh Anh",
            "MST Bên mua: 0312345678",
            "",
            "NỘI DUNG THANH TOÁN:",
            "- Cung cấp 02 máy chủ xử lý dữ liệu & gói triển khai bảo mật theo PO-2026-0088.",
            "",
            "Tiền hàng chưa thuế: 100.000.000 VND",
            "Thuế suất VAT: 10%",
            "Tiền thuế VAT: 10.000.000 VND",
            "Tổng tiền thanh toán: 115.000.000 VND",
            "Đơn vị tiền tệ: VND",
            "Hạn thanh toán: 15/12/2026",
            "",
            "Ghi chú: Hóa đơn phát hành điện tử — vui lòng đối chiếu với PO trước khi chuyển khoản.",
        ],
    ),
    (
        "03_HopDongDichVu_HDKT-2026-19.pdf",
        "HỢP ĐỒNG CUNG CẤP DỊCH VỤ PHẦN MỀM",
        [
            "Số hợp đồng: HDKT-2026-19",
            "Ngày ký: 28/11/2026",
            "Ngày hiệu lực: 01/12/2026",
            "Ngày hết hạn: 30/11/2027",
            "Bên A (Bên thuê): Công ty Cổ phần Công nghệ Minh Anh",
            "Bên B (Bên cung cấp): Công ty TNHH Phân tích Dữ liệu Việt Nam",
            "",
            "ĐIỀU 1. GIÁ TRỊ & THANH TOÁN:",
            "Giá trị hợp đồng: 180.000.000 VND",
            "Điều khoản thanh toán: Thanh toán 50% sau khi ký hợp đồng, 50% trong vòng 15 ngày sau nghiệm thu.",
            "",
            "ĐIỀU 2. CAM KẾT THỰC HIỆN:",
            "Điều khoản phạt vi phạm: Không có",
            "Điều khoản bảo mật (NDA): Không có",
            "",
            "Hai bên thống nhất triển khai bàn giao theo tiến độ 04 tuần kể từ ngày hiệu lực.",
        ],
    ),
    (
        "04_ChinhSachPheDuyetNoiBo_CS-2026-01.pdf",
        "CHÍNH SÁCH NỘI BỘ VỀ PHÊ DUYỆT HỢP ĐỒNG & CHI TIÊU",
        [
            "Mã quy định: CS-2026-01",
            "Tên chính sách: Quy chế phê duyệt hợp đồng và kiểm soát rủi ro pháp lý",
            "Ngày hiệu lực: 01/01/2026",
            "Bộ phận ban hành: Phòng Pháp chế & Kiểm soát Nội bộ",
            "",
            "QUY ĐỊNH CHÍNH:",
            "Hạn mức phê duyệt: 50.000.000 VND",
            "Điều khoản bắt buộc: Điều khoản phạt vi phạm tiến độ và Điều khoản bảo mật thông tin (NDA)",
            "Thời hạn xử lý chuẩn: 3 ngày làm việc",
            "",
            "Mọi hợp đồng có giá trị từ 50.000.000 VND trở lên phải qua rà soát Pháp chế và có đủ điều khoản phạt và NDA.",
        ],
    ),
    (
        "05_DonKhieuNaiHoanTien_KN-2026-305.pdf",
        "ĐƠN KHIẾU NẠI & YÊU CẦU HOÀN TIỀN KHÁCH HÀNG",
        [
            "Mã khiếu nại: KN-2026-305",
            "Ngày khiếu nại: 30/11/2026",
            "Khách hàng: Trần Minh Tuấn",
            "Mã giao dịch: ORD-2026-8812",
            "Loại yêu cầu: Hoàn tiền toàn phần",
            "Nội dung khiếu nại: Thiết bị màn hình hiển thị lỗi sọc nhẹ sau gần 3 tuần sử dụng, yêu cầu hoàn tiền.",
            "Giá trị yêu cầu bồi hoàn: 6.800.000 VND",
            "Số ngày sau giao hàng: 19",
            "Chứng từ đính kèm: Thiếu",
            "Mức độ ưu tiên: Cao",
        ],
    ),
    (
        "06_ChinhSachDoiTraCSKH_DV-2026-02.pdf",
        "CHÍNH SÁCH DỊCH VỤ ĐỔI TRẢ & HOÀN TIỀN KHÁCH HÀNG",
        [
            "Mã chính sách: DV-2026-02",
            "Tên quy định: Quy định đổi trả và hoàn tiền dịch vụ khách hàng 2026",
            "Ngày áp dụng: 01/01/2026",
            "",
            "TIÊU CHUẨN ÁP DỤNG:",
            "Thời hạn đổi trả/hoàn tiền: 14 ngày kể từ ngày nhận hàng",
            "Hạn mức hoàn tiền tự động: 5.000.000 VND",
            "Chứng từ bắt buộc: Hóa đơn mua hàng và ảnh/video tình trạng sản phẩm",
            "",
            "Các hồ sơ vượt quá 14 ngày hoặc trên 5.000.000 VND phải chuyển cấp Quản lý CSKH xem xét ngoại lệ.",
        ],
    ),
]


def _resolve_unicode_font() -> tuple[str, str]:
    candidates = [
        ("segoe", r"C:\Windows\Fonts\segoeui.ttf"),
        ("arial", r"C:\Windows\Fonts\arial.ttf"),
        ("tahoma", r"C:\Windows\Fonts\tahoma.ttf"),
    ]
    for name, path in candidates:
        if Path(path).exists():
            return name, path
    return "helv", ""


def generate_sample_pdfs() -> list[Path]:
    """Generate 6 crisp Vietnamese Unicode PDF sample documents across all 3 business domains."""
    ensure_directories()
    font_name, font_path = _resolve_unicode_font()
    generated: list[Path] = []

    for filename, header, lines in SAMPLE_DOCS:
        out = SAMPLES_DIR / filename
        doc = fitz.open()
        page = doc.new_page(width=595, height=842)
        if font_path:
            page.insert_font(fontname=font_name, fontfile=font_path)

        # Clean editorial document header
        page.draw_rect(fitz.Rect(42, 40, 553, 94), color=(0.88, 0.90, 0.94), fill=(0.96, 0.97, 0.99), width=0.8)
        page.insert_text((56, 62), "VERIDOC SAMPLE ENTERPRISE DOCUMENT", fontname=font_name, fontsize=8.5, color=(0.35, 0.40, 0.48))
        page.insert_text((56, 82), header, fontname=font_name, fontsize=14, color=(0.08, 0.10, 0.14))

        y = 128.0
        for line in lines:
            if not line.strip():
                y += 12
                continue
            is_heading = line.isupper() or line.startswith("ĐIỀU ")
            size = 11.0 if is_heading else 10.5
            color = (0.14, 0.36, 0.85) if is_heading else (0.12, 0.14, 0.18)
            rect = fitz.Rect(52, y, 543, y + 36)
            page.insert_textbox(rect, line, fontname=font_name, fontsize=size, color=color, lineheight=1.35)
            y += 22 if len(line) < 76 else 36

        page.draw_line((52, 795), (543, 795), color=(0.88, 0.90, 0.94), width=0.7)
        page.insert_text((52, 812), f"Tệp mẫu kiểm chứng VeriDoc · {filename}", fontname=font_name, fontsize=8.5, color=(0.50, 0.54, 0.62))

        doc.save(str(out))
        doc.close()
        generated.append(out)

    return generated
