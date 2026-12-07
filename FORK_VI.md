**Language / Ngôn ngữ:** [English](FORK.md) · Tiếng Việt

# Sổ Tay Blender — Bản Fork Dựng Đa Ngôn Ngữ

Kho mã này là một **bản fork phái sinh (downstream fork)** của
[Sổ tay Blender](https://projects.blender.org/blender/blender-manual) chính
thức. Nó bám theo nội dung của Blender một cách trung thực, nhưng bổ sung một bộ
công cụ về dựng tài liệu, dịch thuật, tìm kiếm và giao diện nhằm **dựng và đọc
sổ tay ở nhiều ngôn ngữ cùng một lúc** (tiếng Anh cộng với bất kỳ ngôn ngữ nào
có catalô PO, ví dụ tiếng Việt).

Không có thay đổi nào ở đây động đến *nội dung* của sổ tay. Tất cả chỉ là công cụ
dựng, các phần mở rộng (extension) cho Sphinx, và JavaScript giao diện được đắp
thêm lên trên bản gốc. Nhánh `main` được giữ làm một bản sao sạch của Blender;
toàn bộ tính năng của fork nằm trên `feature/new_make_for_foreign_languages`.

- **Nguồn gốc (Blender):** https://projects.blender.org/blender/blender-manual
- **Bản fork này:** https://github.com/hoangduytran/blender-manual

> **Vì sao lại fork?** Những thay đổi này được phát triển với sự hỗ trợ của AI và
> không được hợp nhất (merge) vào dự án gốc. Đăng tại đây giúp giữ chúng sẵn có
> cho bất kỳ ai muốn dựng đa ngôn ngữ tại máy mình, đồng thời vẫn cho phép bạn
> (và người dùng) kéo về những cập nhật sổ tay liên tục của Blender — xem
> [Đồng bộ với Blender](#đồng-bộ-với-blender).

---

## Mục lục

- [Tổng quan tính năng](#tổng-quan-tính-năng)
  - [1. Dựng và phục vụ đa ngôn ngữ](#1-dựng-và-phục-vụ-đa-ngôn-ngữ)
  - [2. Dựng bản dịch tăng dần nhanh (smart MO shards)](#2-dựng-bản-dịch-tăng-dần-nhanh-smart-mo-shards)
  - [3. Tìm kiếm đa ngôn ngữ dựa trên PO](#3-tìm-kiếm-đa-ngôn-ngữ-dựa-trên-po)
  - [4. Thẻ gợi ý khi đọc (repeatable-record)](#4-thẻ-gợi-ý-khi-đọc-repeatable-record)
  - [5. Tài nguyên tĩnh và ảnh dùng chung](#5-tài-nguyên-tĩnh-và-ảnh-dùng-chung)
  - [6. Giao diện và trải nghiệm đọc](#6-giao-diện-và-trải-nghiệm-đọc)
  - [7. Sửa lỗi phím tắt (:kbd:)](#7-sửa-lỗi-phím-tắt-kbd)
  - [8. Công cụ và hạ tầng](#8-công-cụ-và-hạ-tầng)
- [Tham chiếu các mục tiêu make](#tham-chiếu-các-mục-tiêu-make)
- [Biến môi trường](#biến-môi-trường)
- [Chọn ngôn ngữ của bạn](#chọn-ngôn-ngữ-của-bạn)
- [Bắt đầu nhanh](#bắt-đầu-nhanh)
- [Quy trình biên soạn và dịch thuật hằng ngày](#quy-trình-biên-soạn-và-dịch-thuật-hằng-ngày)
- [Tùy biến ảnh và kiểu dáng](#tùy-biến-ảnh-và-kiểu-dáng)
- [Đồng bộ với Blender](#đồng-bộ-với-blender)
- [Cấu trúc kho mã](#cấu-trúc-kho-mã)

---

## Tổng quan tính năng

### 1. Dựng và phục vụ đa ngôn ngữ

Dựng **mọi** ngôn ngữ đã cấu hình vào cây kết xuất riêng của nó, rồi phục vụ tất
cả từ một trang web cục bộ duy nhất kèm bộ chuyển đổi ngôn ngữ hoạt động được.

- `make build` dựng từng mã trong `BF_LANGS` vào `build/<lang>/`. Tiếng Anh luôn
  được dựng đầu tiên, vì là bên duy nhất được ghi vào `build/shared`. Trình khởi
  chạy (launcher) bắt buộc thứ tự này bất kể thứ tự được yêu cầu, và chỉ bắt đầu
  các ngôn ngữ khác khi tiếng Anh đã công bố tài nguyên dùng chung (xem mục 5).
- `make serve` khởi động một máy chủ hợp nhất tại <http://localhost:8000>, định
  tuyến `/<lang>/…` tới bản dựng tương ứng và chèn vào thanh bên một bộ chuyển
  ngôn ngữ liệt kê đúng các ngôn ngữ hiện có tại máy.
- `make liveall` làm cả hai việc trong một lệnh: các bộ dựng-lại trực tiếp (live)
  cho từng ngôn ngữ (tự nạp lại trong trình duyệt) **cùng với** máy chủ hợp nhất.
  Sửa một tệp `.rst` hoặc một catalô PO thì trang bị ảnh hưởng sẽ tự dựng lại và
  làm mới.
- `make stop` dừng gọn gàng `liveall`/`serve` — máy chủ hợp nhất, mọi bộ dựng-lại
  của từng ngôn ngữ, và các tiến trình Sphinx con bị bỏ rơi.

Cài đặt: [tools/serve_docs.py](tools/serve_docs.py), cùng các mục tiêu `liveall`
/ `build` / `serve` / `stop` trong [Makefile](Makefile).

### 2. Dựng bản dịch tăng dần nhanh (smart MO shards)

Người dịch của Blender duy trì **một** tệp `blender_manual.po` lớn cho mỗi ngôn
ngữ. Biên dịch lại và kết xuất lại toàn bộ catalô sau mỗi lần sửa thì rất chậm.
Bản fork này biên dịch tệp PO khổng lồ thành **một tệp `.mo` cho mỗi tài liệu**
và chỉ dựng lại những tài liệu có bản dịch thực sự thay đổi.

Tính năng nằm trong [tools/incremental/](tools/incremental/) (Incremental
LiveHTML); docstring của gói mô tả từng mô-đun:

- `smart_mo_compile.py` (dòng lệnh) → `compiler.py`: biên dịch
  `locale/<lang>/LC_MESSAGES/blender_manual.po` thành các mảnh (shard) theo từng
  tài liệu dưới `build/.i18n_shards/locale/<lang>/LC_MESSAGES/`. Kiểm tra rẻ
  trước: stat của PO, băm thô, rồi băm ngữ nghĩa/bố cục; khi trùng thì không
  ghi gì, nhưng chỉ khi mọi mảnh và mọi trang trong bộ nhớ đệm vẫn còn. Nếu
  không, chỉ ghi lại mảnh của các trang có mục thay đổi (`state.py`: bộ nhớ
  đệm và snapshot; `shards.py`: tách và ghi có so sánh byte; `touch.py`).
- `outdated.py`, được
  [build_files/extensions/i18n_shards.py](build_files/extensions/i18n_shards.py)
  đăng ký: một tài liệu là *cũ* (outdated) khi mảnh của nó mới hơn lần cuối
  Sphinx đọc tài liệu đó.
- `navigation.py`, cũng do phần mở rộng đó đăng ký: khi một tài liệu được
  thêm, xóa, đổi tên hoặc chuyển sang mục lục (toctree) khác, hoặc một tiêu
  đề hay đề mục thay đổi (tiếng Anh hoặc bản dịch), riêng Sphinx chỉ viết lại
  các trang đã thay đổi, để thanh bên và liên kết trước/sau của mọi trang khác
  bị cũ. Quy tắc này khi đó cho Sphinx viết lại mọi trang từ doctree của nó
  (không đọc lại thêm gì), và sau một lần dựng thành công thì xóa HTML của tài
  liệu đã bị loại bỏ, nhưng chỉ khi tệp nguồn của nó thật sự không còn. Một
  lần dựng bị dừng giữa lúc viết sẽ được lần sau hoàn tất
  (`build/.doctrees/<lang>/incremental_navigation_pending.json`). Các sửa đổi
  thông thường, kể cả bản dịch phần thân văn bản, vẫn giữ lần dựng hẹp.
- `html_rebuild.py`: bên nhận thay đổi PO của máy chủ. Mỗi lúc chỉ một lần dựng
  lại, cho mọi ngôn ngữ (chúng dùng chung `build/shared`); các sửa đổi đến
  trong lúc đó được gộp theo ngôn ngữ thành một lần dựng tiếp theo, đọc PO
  đúng như lúc nó chạy. Một lần dựng lại biên dịch các mảnh rồi chạy
  `sphinx-build` tăng dần bình thường (Sphinx ghi mọi trang nó đã đọc lại; chỉ
  định tên trang sẽ để các trang khác bị cũ). Chỉ thành công khi cả hai trả về
  0; lỗi được ghi log và được thử lại ở lần lưu PO kế tiếp (một lần lưu không
  đổi trang nào thì không gây dựng lại). Dừng hoặc nạp lại máy chủ sẽ dừng lần
  dựng đang chạy và bỏ các lần đang chờ; lần dựng kế tiếp của ngôn ngữ đó sẽ
  bù lại.

Việc mục PO nào thay đổi và chúng nằm trên trang nào là một quy tắc dùng chung,
[tools/common/page_mapping.py](tools/common/page_mapping.py), cho cả trình biên
dịch lẫn bộ theo dõi PO của máy chủ:

- một mục là `[msgctxt\x04]msgid` (các dạng số nhiều nối bằng `\x01`);
- một bản dịch có hiệu lực khi không phải phần đầu, không fuzzy và không rỗng
  (đúng những gì MO cài đặt), nên bỏ `fuzzy` là một thay đổi còn sửa một mục
  fuzzy thì không;
- thay đổi là bản dịch được thêm, sửa, xoá hoặc chuyển sang trang khác; các
  trang bị ảnh hưởng là trang của các mục thay đổi, trước và sau;
- đường dẫn `#:` được phân giải thành một `.rst` có thật dưới `manual/`.

Incremental LiveHTML là tuỳ chọn: `NO_INCREMENTAL=1` (launcher
`--no-incremental`) giữ trình biên dịch mảnh cho bản dựng nhưng bỏ phần trực
tiếp (không dựng lại trang khi PO thay đổi; livehtml không theo dõi PO). Một
bản checkout không có `tools/incremental` dựng từ catalô nguyên khối của Sphinx
(`conf.py` tự chuyển sang). Tìm kiếm và Incremental độc lập với nhau:

| | Có Tìm kiếm | Không Tìm kiếm |
| --- | --- | --- |
| Có Incremental | làm mới chỉ mục và trang khi PO thay đổi | chỉ trang |
| Không Incremental | chỉ chỉ mục tìm kiếm | không gì theo dõi PO |

Tệp PO vẫn là nguồn sự thật duy nhất do con người chỉnh sửa; các mảnh chỉ là sản
phẩm phụ của quá trình dựng.

### 3. Tìm kiếm đa ngôn ngữ dựa trên PO

Một lớp phủ tìm kiếm hoạt động **theo từng ngôn ngữ**, lấy dữ liệu trực tiếp từ
các catalô PO thay vì chỉ mục mặc định chỉ-tiếng-Anh của Sphinx.

- Nhấn <kbd>/</kbd> trên bất kỳ trang nào để mở lớp phủ. Kết quả truyền về theo
  luồng qua Server-Sent Events và liên kết sâu (deep-link) tới đúng **mỏ neo của
  mục (section anchor)**, chứ không chỉ tới trang.
- Mỗi ngôn ngữ được dịch sẽ có `build/<lang>/searchindex.pkl.gz`, dựng bởi
  [tools/search/index_builder.py](tools/search/index_builder.py) từ tệp PO của nó
  (`make search-index`, cũng tự chạy bởi `make build` / `make liveall`).
- Tiếng Anh không có tệp PO, nên
  [build_files/extensions/search_index_builder.py](build_files/extensions/search_index_builder.py)
  dựng chỉ mục tiếng Anh thẳng từ cây tài liệu (doctree) — tương đương với
  `blender_manual.pot` ở ngôn ngữ nguồn.
- So khớp Unicode thuần, không dùng bộ tách gốc từ: tìm kiếm có sẵn của Sphinx
  chạy bộ tách gốc từ Snowball tiếng Anh, làm hỏng tiếng Việt (`này` → `nay`).
  Tùy chọn: Regex (mặc định), Phân biệt chữ hoa/thường và Nguyên từ. Gõ không
  dấu vẫn khớp văn bản có dấu (`thuat ngu` tìm thấy `Thuật Ngữ`).
- Khi máy chủ đang chạy, `search.html?q=…` của Sphinx chuyển sang lớp phủ tìm
  kiếm. Không có máy chủ (HTML tĩnh), trang tìm kiếm của Sphinx vẫn hoạt động.
- Tìm kiếm là tính năng tùy chọn. `make <target> NO_FIND=1` (launcher
  `--no-find`), hoặc một bản checkout không có `tools/search`, sẽ bỏ qua bước
  dựng chỉ mục tìm kiếm và phục vụ không có lớp phủ; mọi bước dựng khác vẫn chạy
  như cũ.
- `serve_docs.py` chỉ giữ một điểm nối, `common.search_hook.load_search()`, có
  bản thay thế vô hiệu khi tắt Tìm kiếm (`--no-find`) hoặc khi chưa cài; tính
  năng nằm trong [tools/search/](tools/search/): `feature.py`, `endpoint.py`,
  `ui.py` + `overlay.html`, cùng `index_builder.py`, `index_loader.py`,
  `index_searcher.py`, `index_refresh.py`, `section_map.py`,
  `searchable_record.py`.
- Máy chủ theo dõi các tệp PO một lần
  ([tools/common/po_changes.py](tools/common/po_changes.py)) và báo cho từng bên
  sử dụng: Tìm kiếm làm mới chỉ mục; việc biên dịch MO + dựng lại HTML
  ([tools/incremental/html_rebuild.py](tools/incremental/html_rebuild.py)) chạy
  trừ khi có `--no-search-html-rebuild` hoặc `--no-incremental`, dù có Tìm kiếm
  hay không. Một bên sử dụng bị lỗi thì được ghi log; các bên khác vẫn chạy.
- `--live` bật việc nạp lại máy chủ tại chỗ (`make restart-server`); liveall
  truyền tùy chọn này. Riêng `--no-search-html-rebuild` vẫn kéo theo `--live`
  như trước; dùng `--no-live` để tách hai việc. Xem docstring của
  `serve_docs.py`.

### 4. Thẻ gợi ý khi đọc (repeatable-record)

Dành cho người học ngôn ngữ khi đọc sổ tay đã dịch, tính năng này thêm những
**thẻ gợi ý (hint pill)** nhỏ nằm trong dòng, hiển thị thuật ngữ tiếng Anh gốc
bên cạnh bản dịch (cùng thông tin thuật ngữ/trùng-gần-đúng), được kết xuất phía
máy chủ.

- [build_files/extensions/repeatable_record.py](build_files/extensions/repeatable_record.py)
  cùng các extension `repeatable_*` đi kèm thu thập các nút có thể dịch nằm trong
  danh sách cho phép (tiêu đề, thuật ngữ, tham chiếu, nhấn mạnh) vào một kho nhỏ
  có thể pickle.
- Nhận diện thuật ngữ tự điển (`.i18n-vi-hint`), gợi ý đặt trong ngoặc đơn (ví dụ
  tiếng Nga `Аддоны (add-ons)`), và báo cáo các trường hợp trùng-gần-đúng, với
  việc so khớp tiếng Anh không phân biệt hoa thường.
- Gợi ý khi đọc không còn bắt buộc phải nằm ở cuối tiêu đề hoặc thuật ngữ. Bộ
  kết xuất repeatable có thể biến một mảnh nguồn ở giữa markup hỗn hợp thành
  thẻ pill, ví dụ `Cài Đặt Sở Thích Người Dùng [User Preferences] ``__package__```,
  đồng thời giữ các mục điều hướng sinh ra/local TOC khớp với tiêu đề trong thân
  trang.
- Các extension: [build_files/extensions/](build_files/extensions/)
  (`repeatable_record.py`, `repeatable_extract.py`, `repeatable_html.py`,
  `repeatable_builder.py`).

### 5. Tài nguyên tĩnh và ảnh dùng chung

Nếu không tối ưu, mỗi bản dựng ngôn ngữ sẽ sao chép `_static` (~10 MB) và
`_images` (~250 MB) vào `build/<lang>/`. Vì các ảnh chụp màn hình giống hệt nhau
giữa các ngôn ngữ, điều đó lãng phí cả dung lượng đĩa lẫn thời gian dựng.

- [build_files/extensions/shared_assets/](build_files/extensions/shared_assets/)
  gom các tài nguyên dùng chung về dưới `build/shared/` và cho mỗi ngôn ngữ tham
  chiếu tới đó, đồng thời vẫn cho phép **ghi đè theo từng ngôn ngữ** (một ảnh đã
  bản địa hóa trong `locale/<lang>/…` sẽ thắng ảnh tiếng Anh dùng chung).
- Chỉ những tệp giống hệt nhau mới được dùng chung. Các tệp Sphinx sinh riêng
  cho từng ngôn ngữ (`documentation_options.js`, `language_data.js`,
  `translations.js`) và mọi tệp ghi đè đều giữ riêng cho từng ngôn ngữ, nên một
  ngôn ngữ không bao giờ làm thay đổi ngôn ngữ khác, bất kể thứ tự dựng.
- `liveall` theo dõi các thư mục ghi đè theo từng ngôn ngữ nên khi thay vào một
  tài nguyên đã bản địa hóa sẽ kích hoạt dựng lại.
- **Tiếng Anh độc quyền sở hữu `build/shared`** (quy tắc lâu dài, 2026-12-06). Chỉ
  bản dựng tiếng Anh mới được tạo, cập nhật hay xóa tệp dùng chung. Mọi ngôn ngữ
  khác, kể cả khi gọi thẳng `sphinx-build -D language=vi`, chỉ được đọc: liên kết
  tới tệp dùng chung có đúng nội dung cần dùng, nếu không thì giữ một bản sao
  riêng và báo lại. Không bao giờ sửa `build/shared`. Tệp dùng chung được thay
  thế nguyên tử, nên bên đọc không bao giờ gặp tệp bị thiếu hay ghi dở.
- **Tiếng Anh trước, do launcher bắt buộc.** Với `make build`, `make html`,
  `make livehtml`, `make serve`/`liveall` (bản dựng ban đầu) và các bộ dựng lại
  của `liveall`, tiếng Anh chạy trước và công bố
  `build/shared/.shared_ready.json`. Các ngôn ngữ khác chỉ bắt đầu sau đó, và
  không ngôn ngữ nào bắt đầu nếu tiếng Anh lỗi. Bản dựng chỉ tiếng Việt dùng lại
  cây đã công bố mà không dựng lại tiếng Anh; nếu cây chưa công bố hoặc thiếu tệp
  thì launcher dựng tiếng Anh trước. Sau đó các ngôn ngữ khác có thể dựng song
  song. Mỗi thư mục ngôn ngữ chỉ có một tiến trình dựng tại một thời điểm. Chi tiết:
  `tests/20260623_001912_shared-static-images-per-language-override-design.md`
  (cập nhật 2026-12-06).
- **Hai cách bố trí.** Tiếng Anh là bên tạo tài nguyên nên không cần cơ chế ghi
  đè: `build/en/_images` là một liên kết thư mục tương đối tới
  `../shared/_images` (ảnh được ghi thẳng vào cây dùng chung), còn
  `build/en/_static` chứa tệp thật và được công bố sang `build/shared/_static`.
  Các ngôn ngữ khác vẫn liên kết từng tệp, nên có thể ghi đè riêng từng tệp. Tiếng
  Anh chỉ quay về liên kết từng tệp khi có ghi đè riêng trong `locale/en/_images`
  hoặc không dùng được liên kết thư mục. HTML giống nhau ở cả hai cách. Bước đối
  chiếu chạy sau các lần ghi của giao diện ở `build-finished` (tệp
  `pygments.css` của Furo), nên nội dung được công bố hay liên kết là nội dung cuối cùng.

### 6. Giao diện và trải nghiệm đọc

Các cải tiến phía trình duyệt được chèn vào mọi trang:

- **Trình xem ảnh phóng to được** —
  [build_files/theme/js/image_viewer.js](build_files/theme/js/image_viewer.js):
  bấm vào một hình trong sổ tay để mở trình xem phóng to được; hiển thị đường dẫn
  độ phân giải nguồn.
- **Thanh chia thanh bên kéo được** —
  [build_files/theme/js/sidebar_splitter.js](build_files/theme/js/sidebar_splitter.js):
  đổi kích thước các thanh bên kiểu 3D bằng cách kéo.

### 7. Sửa lỗi phím tắt (`:kbd:`)

Sphinx tách văn bản `:kbd:` tại dấu cách, `-`, `+`, `^`, làm hỏng các tên phím đã
dịch như tiếng Việt `Dấu Cộng (+) Bàn Số (NumpadPlus)` thành mỗi từ một khối
`<kbd>`. [build_files/extensions/kbd_fix.py](build_files/extensions/kbd_fix.py)
nối lại các chuỗi này và chỉ tách tại các dấu phân cách *ở cấp ngoài cùng* (không
bao giờ bên trong ngoặc đơn, không bao giờ tại dấu cách).

### 8. Công cụ và hạ tầng

- Ghi nhật ký nhẹ nhàng thay cho hạ tầng `application.log` có giới hạn cũ.
- Các hàm trợ giúp dùng chung trong [tools/common/](tools/common/)
  (`constants.py`, `utils.py`).
- Cải tiến công cụ dịch thuật: `po_shortcuts.py`, `update_po.py`,
  `file_translation_progress.py`, `rst_find_reference.py`.
- `tools/resource_integrity.py`: kiểm tra một bản Manual đã dựng (bật hay tắt
  bất kỳ tính năng nào) để tìm tài nguyên cục bộ bị thiếu, liên kết tượng
  trưng (symlink) hỏng, đường dẫn tuyệt đối của máy, trỏ ra ngoài
  `build/<lang>` và `build/shared` hoặc sang ngôn ngữ khác, cùng thiết lập sai
  ngôn ngữ và tệp ghi đè của locale bị lộ sang ngôn ngữ khác; `--compare OTHER`
  so sánh hai bản dựng theo từng tham chiếu. Trả về 1 khi có bất kỳ phát hiện
  nào: `python3 tools/resource_integrity.py --build-root build --langs en vi`.
- Một bộ kiểm thử chấp nhận đa nền tảng dưới [tests/](tests/) (tìm kiếm,
  repeatable-record, tài nguyên dùng chung, PO shortcuts, ghi nhật ký đa tiến
  trình) cùng các tài liệu thiết kế/kế hoạch.

---

## Tham chiếu các mục tiêu make

Chạy `make help` để có danh sách đầy đủ chính thức. Những điểm nổi bật được thêm
hoặc thay đổi bởi bản fork này:

| Mục tiêu | Tác dụng |
| --- | --- |
| `make build` | Dựng mọi ngôn ngữ trong `BF_LANGS` vào `build/<lang>/`, rồi dựng chỉ mục tìm kiếm. |
| `make remake` | `make clean` + `make build`. |
| `make liveall` | Dựng lại trực tiếp toàn bộ `BF_LANGS` **và** phục vụ tại <http://localhost:8000> (một lệnh). |
| `make serve` | Phục vụ thư mục `build/` hiện có kèm chuyển đổi ngôn ngữ. |
| `make stop` | Dừng `liveall`/`serve` đang chạy (máy chủ + các bộ dựng-lại + tiến trình Sphinx). |
| `make search-index` | Dựng (lại) `build/<lang>/searchindex.pkl.gz` cho mỗi ngôn ngữ có tệp PO. |
| `make livehtml-direct` | Tự dựng một ngôn ngữ vào `build/<lang>/` (dùng kèm `make serve`). |
| `make html` | Bản dựng HTML một-ngôn-ngữ tiêu chuẩn (hành vi gốc). |
| `make checkout_locale <mã>` | Lấy catalô bản dịch (ví dụ `make checkout_locale vi fr`) từ kho dịch thuật của Blender về `locale/`. |
| `make update_po` | Cập nhật catalô thông điệp PO. |
| `make report_po_progress` | Báo cáo tiến độ dịch / các chuỗi fuzzy. |
| `make local` | Bổ trợ: chế độ ngoại tuyến — intersphinx chỉ dùng các inventory đã lưu, không truy cập mạng (ví dụ `make remake local`). Phần mở rộng vẫn được nạp, nên chuyển qua lại giữa dựng trực tuyến và ngoại tuyến không còn làm mất hiệu lực bộ nhớ đệm của Sphinx. |

## Biến môi trường

| Biến | Ý nghĩa |
| --- | --- |
| `BF_LANG` | Mã ngôn ngữ cho bản dựng hiện tại (mặc định `en`). Truyền cho Sphinx dưới dạng `-D language=<mã>`. |
| `BF_LANGS` | Mã ngôn ngữ cần dựng, cách nhau bằng dấu cách hoặc dấu phẩy (mặc định: mọi ngôn ngữ có `locale/<mã>/LC_MESSAGES/blender_manual.po`). Được phân giải một lần bởi `tools/launcher.py`: tiếng Anh luôn đứng đầu (bên duy nhất ghi vào `build/shared`, nên `BF_LANGS="vi ru"` trở thành `en vi ru`), mã trùng bị loại, và mã không có catalogue sẽ báo lỗi. `make snapshot` in ra cấu hình đã phân giải. |
| `NO_FIND` | `1`: không có Tìm kiếm (không có bước chỉ mục, không có lớp phủ). |
| `NO_INCREMENTAL` | `1`: không có phần trực tiếp của Incremental LiveHTML (không dựng lại trang khi PO thay đổi). |
| `NO_INTERSPHINX` | Khi khác rỗng (tương đương bổ trợ `local`), intersphinx chỉ dùng inventory đã lưu — không cần truy cập mạng. |

Ví dụ — dựng tiếng Anh + tiếng Việt và phục vụ trực tiếp:

```bash
make liveall BF_LANGS="en vi"
```

---

## Chọn ngôn ngữ của bạn

**Kho mã này không kèm theo dữ liệu bản dịch nào.** Thư mục `locale/` không được
đưa vào git, nên bạn tự do kéo về bất kỳ ngôn ngữ nào bạn muốn. Bản dịch đến từ
chính dự án
[blender-manual-translations](https://projects.blender.org/blender/blender-manual-translations)
của Blender, lấy về bằng:

```bash
make checkout_locale vi          # một ngôn ngữ
make checkout_locale vi fr ru    # nhiều ngôn ngữ cùng lúc
make checkout_locale             # tương tác: nhắc nhập các mã
```

Lệnh này lấy thưa (sparse-checkout) `locale/<lang>/LC_MESSAGES/blender_manual.po`
cho từng mã. Tiếng Anh không cần catalô (nó là ngôn ngữ nguồn). Sau khi lấy về
một ngôn ngữ, nó sẽ sẵn sàng cho mọi mục tiêu dựng/phục vụ; truyền các mã bạn
muốn qua `BF_LANGS` (hoặc dựa vào việc tự nhận từ `locale/`).

## Bắt đầu nhanh

```bash
# 1. Sao chép (clone) bản fork
git clone git@github.com:hoangduytran/blender-manual.git
cd blender-manual

# 2. Thiết lập môi trường một lần (tạo virtualenv cho Sphinx)
make setup

# 3. Lấy ngôn ngữ bạn muốn (bỏ qua nếu chỉ dùng tiếng Anh)
make checkout_locale vi

# 4. Dựng + phục vụ trực tiếp tiếng Anh cùng các ngôn ngữ bạn chọn
make liveall BF_LANGS="en vi"
# → mở http://localhost:8000  (nhấn '/' để tìm kiếm, bộ chuyển ngôn ngữ ở thanh bên)

# Dừng tất cả
make stop
```

Chỉ dùng tiếng Anh thì không cần bước `checkout_locale`:

```bash
make liveall                 # chỉ tiếng Anh
```

Dựng trang tĩnh mà không chạy máy chủ trực tiếp:

```bash
make checkout_locale vi
make build BF_LANGS="en vi"
make serve BF_LANGS="en vi"
```

---

## Quy trình biên soạn và dịch thuật hằng ngày

Máy chủ `liveall` là trung tâm cho cả hai công việc: nó theo dõi các tệp nguồn
`.rst` tiếng Anh **và** catalô PO của từng ngôn ngữ, chỉ dựng lại phần thay đổi,
và tự làm mới trình duyệt. Khởi động một lần rồi để nó chạy:

```bash
make liveall BF_LANGS="en vi"     # tiếng Anh + tiếng Việt, trực tiếp, tại :8000
make stop                          # khi bạn xong việc
```

Nó theo dõi gì (theo từng ngôn ngữ): `manual/**.rst`, `locale/<lang>/LC_MESSAGES`
(các tệp PO), các thư mục ghi đè theo ngôn ngữ, và `build_files/` (giao diện +
extension).

### Viết / sửa nội dung tiếng Anh (RST)

1. Khi `liveall` đang chạy, sửa bất kỳ trang nào dưới `manual/**/*.rst`.
2. Khi lưu, mọi ngôn ngữ đã dựng sẽ dựng lại; trang **tiếng Anh** làm mới ngay
   lập tức. Các ngôn ngữ đã dịch sẽ hiển thị văn bản tiếng Anh làm *dự phòng*
   cho mọi chuỗi mới hoặc đã đổi cho đến khi nó được dịch.
3. Khi bạn đã thêm hoặc đổi chuỗi tiếng Anh, hãy làm mới catalô của người dịch để
   các mã thông điệp mới đến được tay họ:

   ```bash
   make update_po
   ```

   Lệnh này cập nhật `locale/<lang>/LC_MESSAGES/blender_manual.po` cho mọi ngôn
   ngữ với các `msgid` mới/đã đổi (để trống chưa dịch hoặc đánh dấu fuzzy để
   người dịch điền). Chạy nó mỗi khi văn bản nguồn tiếng Anh thay đổi, không phải
   sau mỗi lần sửa.

### Dịch sang một ngôn ngữ nước ngoài (PO)

1. Giữ `liveall` đang chạy. Mở `locale/<lang>/LC_MESSAGES/blender_manual.po` và
   điền các mục `msgstr` (trực tiếp, hoặc dùng các trợ thủ PO của dự án trong
   [tools/translations/](tools/translations/)).
2. Khi lưu:
   - trình biên dịch mảnh (`tools/incremental`) biên dịch lại **chỉ** những
     mảnh tài liệu có bản dịch thay đổi,
   - ngôn ngữ đó dựng lại và trình duyệt làm mới,
   - bộ theo dõi PO của máy chủ làm mới **chỉ mục tìm kiếm** của ngôn ngữ đó,
     nên tìm kiếm cũng phản ánh ngay bản dịch mới của bạn.
3. Kiểm tra mức độ bao phủ bất cứ lúc nào:

   ```bash
   make report_po_progress           # số đã dịch / fuzzy / chưa dịch
   ```

### Các lựa chọn nhẹ hơn cho một ngôn ngữ

Khi bạn chỉ quan tâm tới một ngôn ngữ, các lệnh này nhẹ hơn `liveall`:

```bash
make livehtml BF_LANG=vi            # một ngôn ngữ, trực tiếp, phục vụ tại :8000
# — hoặc, dựng vào build/<lang>/ và phục vụ riêng (hai cửa sổ terminal):
make livehtml-direct BF_LANG=vi     # terminal 1: bộ dựng-lại
make serve BF_LANGS="en vi"         # terminal 2: máy chủ hợp nhất kèm bộ chuyển
```

> Nhắc lại: `BF_LANGS` luôn dựng tiếng Anh đầu tiên (bên duy nhất ghi vào
> `build/shared`), nên `BF_LANGS="vi"` được hiểu là `"en vi"`. `make html
> BF_LANG=vi` chỉ dựng tiếng Việt khi tiếng Anh đã công bố `build/shared`, nếu
> chưa thì dựng tiếng Anh trước.

## Tùy biến ảnh và kiểu dáng

Có ba cách khác nhau để thêm tài nguyên của riêng bạn, tùy theo bạn muốn **thay
một ảnh chụp màn hình cho một ngôn ngữ**, **đổi kiểu dáng cho cả giao diện**, hay
**thêm ảnh nội dung mới**.

### A. Ghi đè ảnh / tệp tĩnh theo từng ngôn ngữ (không sửa mã)

Nhờ extension [tài nguyên dùng chung](#5-tài-nguyên-tĩnh-và-ảnh-dùng-chung), bất
kỳ ngôn ngữ nào cũng có thể ghi đè hoặc thêm một tài nguyên bằng cách đặt một tệp
dưới `locale/<lang>/_images/` hoặc `locale/<lang>/_static/`, **giữ nguyên đường
dẫn tương đối** mà sổ tay dùng. Bản ghi đè thắng bản tiếng Anh dùng chung; mọi
thứ khác vẫn liên kết tới cây dùng chung.

```text
# Thay một ảnh chụp tiếng Anh bằng ảnh tiếng Việt:
locale/vi/_images/render/cycles/gpu_rendering.png   # cùng đường dẫn với ảnh EN

# Thêm một tệp tĩnh chỉ-cho-tiếng-Việt (ví dụ chỉnh CSS hoặc phông bản địa hóa):
locale/vi/_static/css/vi_overrides.css
```

- Tiếng Anh cũng có thể ghi đè tài nguyên dùng chung của chính nó theo cách đó,
  qua `locale/en/_images/…` và `locale/en/_static/…`.
- `make liveall` theo dõi các thư mục ghi đè này (`OVERRIDE_SUBDIRS = _images
  _static`), nên thả vào hoặc thay một tệp sẽ tự kích hoạt dựng lại và làm mới.
- Không cần sửa `conf.py` hay Makefile — các bản ghi đè được phân giải theo đường
  dẫn lúc dựng.

### B. CSS / JavaScript cho cả giao diện (mọi ngôn ngữ)

Các tài nguyên tĩnh của giao diện nằm trong **`build_files/theme/`** (đăng ký làm
`html_static_path` của Sphinx). Để thêm một biểu kiểu (stylesheet) hay script
toàn trang:

1. Thả tệp vào cây giao diện, ví dụ `build_files/theme/css/my_overrides.css` hoặc
   `build_files/theme/js/my_widget.js`.
2. Đăng ký nó trong [manual/conf.py](manual/conf.py) ở khối `furo`:

   ```python
   html_css_files = [
       "css/theme_overrides.css",
       "css/version_switch.css",
       "fonts/bl-icons.css",
       "css/my_overrides.css",   # ← biểu kiểu của bạn
   ]
   html_js_files = [
       "js/version_switch.js",
       "js/sidebar_splitter.js",
       "js/image_viewer.js",
       "js/my_widget.js",        # ← script của bạn
   ]
   ```

Đây đúng là cách mà chính [image_viewer.js](build_files/theme/js/image_viewer.js)
và [sidebar_splitter.js](build_files/theme/js/sidebar_splitter.js) của fork được
gắn vào, hãy noi theo chúng làm ví dụ chạy được. Đổi kiểu dáng các phần tử có sẵn
thì tốt nhất làm trong `css/theme_overrides.css` (được nạp sau mặc định của Furo,
nên quy tắc của bạn thắng).

### C. Ảnh nội dung mới (được tham chiếu từ `.rst`)

Với ảnh xuất hiện *trong văn bản sổ tay* (hình, ảnh chụp bạn thêm vào một trang),
hãy theo quy ước gốc của Blender: đặt tệp dưới `manual/images/` và tham chiếu từ
`.rst` bằng chỉ thị `figure`/`image` thông thường. Những ảnh này tự động dùng
chung cho mọi ngôn ngữ; chỉ bản địa hóa khi cần qua cách **A** ở trên.

> Mẹo: giữ tài nguyên giao diện riêng của fork trong `build_files/theme/` và ảnh
> nội dung trong `manual/images/`. Việc tách biệt đó giúp các lần đồng bộ nội
> dung từ gốc (vốn động đến `manual/`) hiếm khi đụng độ với tùy biến giao diện
> của bạn.

## Đồng bộ với Blender

Toàn bộ ý nghĩa của mô hình fork: **giữ nội dung Blender luôn mới nhất trong khi
vẫn giữ các thay đổi công cụ này.** `main` phản ánh Blender (cộng thêm một script
khởi tạo `nmake_locale.sh`); phần việc
của fork nằm trên `feature/new_make_for_foreign_languages`, và bạn đưa các thay
đổi từ gốc *vào* nhánh đó bằng cách **hợp nhất (merge)** (không bao giờ rebase —
hợp nhất nghĩa là người đã sao chép nhánh có thể `git pull` an toàn, không
force-push).

### Thiết lập remote một lần

Đã được cấu hình sẵn trong bản làm việc của người duy trì. Nếu bạn vừa clone mới:

```bash
git remote add upstream https://projects.blender.org/blender/blender-manual.git
git remote set-url --push upstream DISABLE   # an toàn: không bao giờ đẩy lên Blender
```

### Cập nhật định kỳ (chạy mỗi khi sổ tay Blender thay đổi)

```bash
git fetch upstream

# Cập nhật main với thay đổi của Blender (main cũng chứa nmake_locale.sh,
# nên dùng merge thường, không dùng --ff-only — vẫn sạch vì Blender không
# bao giờ động đến script khởi tạo này)
git checkout main
git merge upstream/main
git push origin main

# Đưa cập nhật của Blender vào fork, vẫn giữ công cụ của ta
git checkout feature/new_make_for_foreign_languages
git merge upstream/main          # giải quyết xung đột nếu có, rồi:
git push origin feature/new_make_for_foreign_languages
```

Xung đột, nếu có, gần như luôn nằm ở các tệp **nội dung** `.rst` (lấy bản của
gốc) chứ không phải ở phần `tools/`, `build_files/`, hay `Makefile` mà fork thêm
vào, vì gốc không bao giờ động đến chúng.

### Đồng bộ tự động hằng tuần

[.github/workflows/sync-upstream.yml](.github/workflows/sync-upstream.yml) chạy
mỗi thứ Hai (và theo yêu cầu qua tab Actions). Nó cập nhật `main` (hợp nhất thay
đổi của Blender), thử hợp nhất `upstream/main` vào nhánh fork, rồi hoặc là:

- **mở một pull request** với các cập nhật đã hợp nhất (hợp nhất sạch), hoặc
- **mở một issue** liệt kê các tệp xung đột (cần giải quyết thủ công).

Không có gì bị force-push và nhánh fork không bao giờ bị bot sửa trực tiếp — bạn
xem lại và hợp nhất PR.

> ℹ️ **Lưu ý:** GitHub chỉ chạy Action theo lịch từ **nhánh mặc định**. Nếu bạn
> giữ `main` làm nhánh mặc định (và là bản sao sạch), việc đồng bộ tự động này sẽ
> không tự chạy — hãy dùng các lệnh thủ công ở trên.

---

## Cấu trúc kho mã

```
build_files/extensions/   Các extension Sphinx do fork thêm
  i18n_shards.py            đăng ký tools/incremental/outdated.py và navigation.py với Sphinx
  kbd_fix.py                tách lại :kbd: cho tên phím đã dịch
  search_index_builder.py   chỉ mục tìm kiếm ngôn ngữ nguồn (tiếng Anh)
  shared_assets/            dùng chung _static/_images giữa các ngôn ngữ
  repeatable_*.py           thu thập/kết xuất thẻ gợi ý khi đọc
build_files/theme/js/      JavaScript giao diện (image_viewer, sidebar_splitter)
tools/serve_docs.py        máy chủ phát triển đa ngôn ngữ hợp nhất
tools/translations/        công cụ PO (update_po, báo cáo tiến độ)
tools/incremental/         Incremental LiveHTML: trình biên dịch mảnh, quy tắc cũ, dựng lại khi PO đổi
tools/search/              chỉ mục tìm kiếm dựa trên PO + bộ tìm
tools/common/              hằng số/tiện ích dùng chung, cấu hình dựng, bộ theo dõi PO, ánh xạ trang
tests/                     kiểm thử chấp nhận + tài liệu thiết kế/kế hoạch
Makefile                   các mục tiêu dựng/phục vụ/dừng đa ngôn ngữ
```

Về hướng dẫn đóng góp cho gốc, hướng dẫn văn phong, và dự án dịch thuật, xem
[README_VI.md](README_VI.md).
