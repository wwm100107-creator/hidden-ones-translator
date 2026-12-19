from __future__ import annotations

import json
import re
from pathlib import Path

from app.config import USER_GLOSSARY_PATH

# Exact UI labels and short game terms for The Hidden Ones (异人之下) — instant 0ms translation
EXACT_UI_GLOSSARY: dict[str, str] = {
    # Game Title & Main Menu
    "异人之下": "Dị Nhân Chi Hạ",
    "开始游戏": "Bắt đầu game",
    "进入游戏": "Vào game",
    "点击屏幕继续": "Nhấn màn hình để tiếp tục",
    "点击任意位置继续": "Nhấn bất kỳ đâu để tiếp tục",
    "点击继续": "Nhấn để tiếp tục",
    "切换账号": "Đổi tài khoản",
    "退出登录": "Đăng xuất",
    "退出游戏": "Thoát game",
    "返回登录": "Về màn hình đăng nhập",
    "公告": "Thông báo",
    "活动": "Sự kiện",
    "邮件": "Thư",
    "好友": "Bạn bè",
    "战队": "Chiến đội",
    "公会": "Bang hội",
    "商城": "Cửa hàng",
    "商店": "Cửa hàng",
    "背包": "Túi đồ",
    "仓库": "Kho đồ",
    "任务": "Nhiệm vụ",
    "日常任务": "Nhiệm vụ ngày",
    "周常任务": "Nhiệm vụ tuần",
    "主线任务": "Nhiệm vụ chính tuyến",
    "支线任务": "Nhiệm vụ phụ",
    "成就": "Thành tựu",
    "图鉴": "Bách khoa",
    "排行榜": "Bảng xếp hạng",
    "战绩": "Lịch sử đấu",
    "个人信息": "Thông tin cá nhân",
    "个人主页": "Trang cá nhân",
    "通行证": "Thẻ chiến đấu",
    "战令": "Thẻ chiến đấu",
    "签到": "Điểm danh",
    "福利": "Phúc lợi",
    "招募": "Chiêu mộ",
    "抽卡": "Quay tướng",
    "角色": "Nhân vật",
    "异人": "Dị Nhân",
    "异人录": "Danh sách Dị Nhân",
    "身外身": "Thân Ngoại Thân",
    "法宝": "Pháp bảo",
    "装备": "Trang bị",
    "外观": "Ngoại trang",
    "时装": "Trang phục",
    "装扮": "Trang phục",
    "称号": "Danh hiệu",
    "头像": "Ảnh đại diện",
    "头像框": "Khung ảnh đại diện",

    # Game Modes & Matchmaking
    "剧情": "Cốt truyện",
    "剧情模式": "Chế độ cốt truyện",
    "故事模式": "Chế độ cốt truyện",
    "对战": "Đối kháng",
    "竞技": "Đấu trường",
    "匹配": "Ghép trận",
    "开始匹配": "Bắt đầu ghép trận",
    "取消匹配": "Hủy ghép trận",
    "匹配中": "Đang ghép trận",
    "排位": "Đấu hạng",
    "排位赛": "Đấu hạng",
    "天梯": "Xếp hạng",
    "联赛": "Giải đấu",
    "演武": "Diễn võ",
    "训练": "Luyện tập",
    "训练场": "Phòng tập",
    "练习模式": "Chế độ tập luyện",
    "教学": "Hướng dẫn",
    "新手教学": "Hướng dẫn tân thủ",
    "挑战": "Thử thách",
    "副本": "Phó bản",
    "试炼": "Thí luyện",
    "无尽试炼": "Thí luyện vô tận",
    "自定义房间": "Phòng tùy chỉnh",
    "创建房间": "Tạo phòng",
    "加入房间": "Vào phòng",
    "观战": "Xem trận",
    "回放": "Xem lại",
    "准备": "Sẵn sàng",
    "取消准备": "Hủy sẵn sàng",
    "开始": "Bắt đầu",
    "继续": "Tiếp tục",
    "跳过": "Bỏ qua",
    "自动": "Tự động",
    "自动播放": "Tự động phát",
    "暂停": "Tạm dừng",
    "重开": "Chơi lại",
    "重新挑战": "Thử lại",
    "投降": "Đầu hàng",
    "认输": "Nhận thua",
    "胜利": "Chiến thắng",
    "失败": "Thất bại",
    "平局": "Hòa",

    # Combat & Skills
    "技能": "Kỹ năng",
    "技能介绍": "Giới thiệu kỹ năng",
    "技能说明": "Mô tả kỹ năng",
    "招式": "Chiêu thức",
    "出招表": "Bảng chiêu thức",
    "连招": "Combo",
    "连击": "Liên kích",
    "普攻": "Đánh thường",
    "普通攻击": "Đánh thường",
    "轻攻击": "Đánh nhẹ",
    "重攻击": "Đánh nặng",
    "平招": "Bình chiêu",
    "险招": "Hiểm chiêu",
    "绝技": "Tuyệt kỹ",
    "必杀": "Tất sát",
    "必杀技": "Tuyệt chiêu tất sát",
    "奥义": "Áo nghĩa",
    "大招": "Chiêu cuối",
    "被动": "Nội tại",
    "被动技能": "Kỹ năng nội tại",
    "格挡": "Đỡ đòn",
    "防御": "Phòng thủ",
    "完美防御": "Đỡ đòn hoàn hảo",
    "弹反": "Phản đòn",
    "闪避": "Né tránh",
    "极限闪避": "Né hoàn hảo",
    "受身": "Thoát khống",
    "脱身": "Thoát thân",
    "破防": "Phá giáp",
    "霸体": "Siêu giáp",
    "僵直": "Khựng đòn",
    "浮空": "Hất tung",
    "倒地": "Ngã xuống",
    "击飞": "Đánh bay",
    "控制": "Khống chế",
    "抓取": "Bắt giữ",
    "投技": "Đòn vật",
    "蓄力": "Tụ lực",
    "冷却": "Hồi chiêu",
    "冷却时间": "Thời gian hồi chiêu",
    "消耗": "Tiêu hao",
    "炁": "Khí",
    "体力": "Thể lực",
    "耐力": "Thể lực",
    "生命": "Máu",
    "生命值": "Lượng máu",
    "攻击": "Tấn công",
    "攻击力": "Lực công",
    "防御力": "Lực thủ",
    "暴击": "Bạo kích",
    "伤害": "Sát thương",
    "治疗": "Hồi máu",
    "护盾": "Lá chắn",

    # Common Buttons & Dialogs
    "确认": "Xác nhận",
    "确定": "Xác nhận",
    "取消": "Hủy",
    "返回": "Quay lại",
    "关闭": "Đóng",
    "保存": "Lưu",
    "保存设置": "Lưu cài đặt",
    "重置": "Đặt lại",
    "恢复默认": "Khôi phục mặc định",
    "应用": "Áp dụng",
    "使用": "Sử dụng",
    "装备中": "Đang trang bị",
    "已装备": "Đã trang bị",
    "卸下": "Tháo ra",
    "升级": "Nâng cấp",
    "强化": "Cường hóa",
    "突破": "Đột phá",
    "解锁": "Mở khóa",
    "领取": "Nhận",
    "一键领取": "Nhận tất cả",
    "已领取": "Đã nhận",
    "前往": "Đi tới",
    "查看": "Xem",
    "详情": "Chi tiết",
    "更多": "Thêm",
    "筛选": "Lọc",
    "排序": "Sắp xếp",
    "搜索": "Tìm kiếm",
    "发送": "Gửi",
    "复制": "Sao chép",
    "删除": "Xóa",
    "修改": "Chỉnh sửa",
    "更换": "Thay đổi",
    "购买": "Mua",
    "兑换": "Đổi",
    "免费": "Miễn phí",
    "开启": "Bật",
    "关闭中": "Đang đóng",
    "已开启": "Đã bật",
    "已关闭": "Đã tắt",
    "开": "Bật",
    "关": "Tắt",
    "是": "Có",
    "否": "Không",
    "高": "Cao",
    "中": "Trung bình",
    "低": "Thấp",
    "极高": "Rất cao",
    "超高": "Siêu cao",
    "自定义": "Tùy chỉnh",

    # Settings & Graphics
    "设置": "Cài đặt",
    "系统设置": "Cài đặt hệ thống",
    "游戏设置": "Cài đặt game",
    "基础设置": "Cài đặt cơ bản",
    "画面": "Đồ họa",
    "画面设置": "Cài đặt đồ họa",
    "画质": "Chất lượng hình ảnh",
    "画质设置": "Cài đặt đồ họa",
    "显示模式": "Chế độ hiển thị",
    "窗口模式": "Chế độ cửa sổ",
    "全屏": "Toàn màn hình",
    "全屏模式": "Toàn màn hình",
    "独占全屏": "Toàn màn hình độc quyền",
    "无边框": "Không viền",
    "无边框窗口": "Cửa sổ không viền",
    "无边框全屏": "Toàn màn hình không viền",
    "窗口化": "Cửa sổ",
    "分辨率": "Độ phân giải",
    "帧率": "Tốc độ khung hình (FPS)",
    "帧率上限": "Giới hạn FPS",
    "垂直同步": "Đồng bộ dọc (V-Sync)",
    "抗锯齿": "Khử răng cưa",
    "阴影质量": "Chất lượng đổ bóng",
    "特效质量": "Chất lượng hiệu ứng",
    "贴图质量": "Chất lượng vân bề mặt",
    "渲染精度": "Độ phân giải kết xuất",
    "动态模糊": "Làm mờ chuyển động",
    "光线追踪": "Dò tia (Ray Tracing)",
    "声音": "Âm thanh",
    "音频": "Âm thanh",
    "声音设置": "Cài đặt âm thanh",
    "主音量": "Âm lượng tổng",
    "背景音乐": "Nhạc nền",
    "音效": "Hiệu ứng âm thanh",
    "语音": "Giọng nói",
    "语言": "Ngôn ngữ",
    "操作": "Điều khiển",
    "操作设置": "Cài đặt điều khiển",
    "按键设置": "Thiết lập phím",
    "键位设置": "Thiết lập phím",
    "手柄": "Tay cầm",
    "灵敏度": "Độ nhạy",
    "镜头灵敏度": "Độ nhạy camera",
    "网络": "Mạng",
    "延迟": "Độ trễ (Ping)",
    "账号": "Tài khoản",
    "客服": "Hỗ trợ",
    "帮助": "Trợ giúp",
    "反馈": "Phản hồi",
    "隐私": "Quyền riêng tư",
}

# Lore, characters, factions, and martial arts terms for The Hidden Ones (异人之下 / 一人之下)
LORE_TERMS: dict[str, str] = {
    # Main & popular characters
    "张楚岚": "Trương Sở Lam",
    "冯宝宝": "Phùng Bảo Bảo",
    "宝儿姐": "chị Bảo Nhi",
    "徐三": "Từ Tam",
    "徐四": "Từ Tứ",
    "徐翔": "Từ Tường",
    "王也": "Vương Dã",
    "诸葛青": "Gia Cát Thanh",
    "张灵玉": "Trương Linh Ngọc",
    "张之维": "Trương Chi Duy",
    "老天师": "Lão Thiên Sư",
    "田晋中": "Điền Tấn Trung",
    "陆瑾": "Lục Cẩn",
    "陆玲珑": "Lục Linh Lung",
    "风莎燕": "Phong Sa Yến",
    "风星潼": "Phong Tinh Đồng",
    "风正豪": "Phong Chính Hào",
    "贾正亮": "Giả Chính Lượng",
    "夏禾": "Hạ Hòa",
    "沈冲": "Thẩm Xung",
    "高宁": "Cao Ninh",
    "窦梅": "Đậu Mai",
    "四张狂": "Tứ Trương Cuồng",
    "龚庆": "Cung Khánh",
    "吕良": "Lữ Lương",
    "吕慈": "Lữ Từ",
    "王并": "Vương Tịnh",
    "王蔼": "Vương Ái",
    "马仙洪": "Mã Tiên Hồng",
    "陈朵": "Trần Đóa",
    "肖自在": "Tiêu Tự Tại",
    "黑管儿": "Hắc Quản Nhi",
    "王震球": "Vương Chấn Cầu",
    "老孟": "Lão Mạnh",
    "巴伦": "Baron",
    "荣山": "Vinh Sơn",
    "张怀义": "Trương Hoài Nghĩa",
    "无根生": "Vô Căn Sinh",
    "苑陶": "Uyển Đào",
    "丁嶋安": "Đinh Đảo An",
    "如花": "Như Hoa",
    "诸葛萌": "Gia Cát Manh",
    "诸葛白": "Gia Cát Bạch",
    "柳妍妍": "Liễu Nghiên Nghiên",
    "枳瑾花": "Chỉ Cẩn Hoa",
    "藏龙": "Tàng Long",
    "白式雪": "Bạch Thức Tuyết",
    "唐妙兴": "Đường Diệu Hưng",
    "火如花": "Hỏa Như Hoa",

    # Factions & Places
    "哪都通": "Na Đô Thông",
    "哪都通快递": "Chuyển phát Na Đô Thông",
    "全性": "Toàn Tính",
    "全性妖人": "yêu nhân Toàn Tính",
    "龙虎山": "Long Hổ Sơn",
    "天师府": "Thiên Sư Phủ",
    "武当山": "Vũ Đang Sơn",
    "武当": "Vũ Đang",
    "武侯派": "Vũ Hầu Phái",
    "天下会": "Thiên Hạ Hội",
    "十佬": "Thập Lão",
    "罗天大醮": "La Thiên Đại Tiếu",
    "碧游村": "Bích Du Thôn",
    "唐门": "Đường Môn",
    "湘西": "Tương Tây",
    "陆家": "Lục Gia",
    "吕家": "Lữ Gia",
    "王家": "Vương Gia",
    "诸葛家": "Gia Cát Gia",

    # Eight Supremes (八奇技) & Famous Techniques
    "八奇技": "Bát Kỳ Kỹ",
    "炁体源流": "Khí Thể Nguyên Lưu",
    "气体源流": "Khí Thể Nguyên Lưu",
    "拘灵遣将": "Câu Linh Khiển Tướng",
    "风后奇门": "Phong Hậu Kỳ Môn",
    "神机百炼": "Thần Cơ Bách Luyện",
    "通天箓": "Thông Thiên Lục",
    "双全手": "Song Toàn Thủ",
    "六库仙贼": "Lục Khố Tiên Tặc",
    "大罗洞观": "Đại La Động Quan",
    "金光咒": "Kim Quang Chú",
    "雷法": "Lôi Pháp",
    "阳五雷": "Dương Ngũ Lôi",
    "阴五雷": "Âm Ngũ Lôi",
    "五雷正法": "Ngũ Lôi Chính Pháp",
    "绛宫雷": "Giáng Cung Lôi",
    "水脏雷": "Thủy Tạng Lôi",
    "掌心雷": "Chưởng Tâm Lôi",
    "迅雷": "Tấn Lôi",
    "阿威十八式": "A Uy Thập Bát Thức",
    "老农功": "Lão Nông Công",
    "逆生三重": "Nghịch Sinh Tam Trọng",
    "明魂术": "Minh Hồn Thuật",
    "缩地成寸": "Súc Địa Thành Thốn",
    "乱金柝": "Loạn Kim Thác",
    "太极劲": "Thái Cực Kình",
    "云手": "Vân Thủ",
    "武侯奇门": "Vũ Hầu Kỳ Môn",
    "离字": "Ly Tự",
    "巽字": "Tốn Tự",
    "坤字": "Khôn Tự",
    "坎字": "Khảm Tự",
    "艮字": "Cấn Tự",
    "震字": "Chấn Tự",
    "乾字": "Càn Tự",
    "兑字": "Đoài Tự",
    "天师度": "Thiên Sư Độ",
    "甲申之乱": "Loạn Giáp Thân",
    "三十六贼": "Tam Thập Lục Tặc",
    "异人界": "giới Dị Nhân",
    "异人": "Dị Nhân",
    "炼炁": "Luyện Khí",
    "行炁": "Hành Khí",
    "御物": "Ngự Vật",
    "红手": "Hồng Thủ",
    "蓝手": "Lam Thủ",
    "奇门局": "Kỳ Môn Cục",
    "中宫": "Trung Cung",
}

# Common Vietnamese post-processing fixes for machine-translated Chinese gaming text
POST_FIX_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bZhang Chulan\b", re.I), "Trương Sở Lam"),
    (re.compile(r"\bFeng Baobao\b", re.I), "Phùng Bảo Bảo"),
    (re.compile(r"\bWang Ye\b", re.I), "Vương Dã"),
    (re.compile(r"\bZhuge Qing\b", re.I), "Gia Cát Thanh"),
    (re.compile(r"\bZhang Lingyu\b", re.I), "Trương Linh Ngọc"),
    (re.compile(r"\bNadutong\b", re.I), "Na Đô Thông"),
    (re.compile(r"\bQuanxing\b", re.I), "Toàn Tính"),
    (re.compile(r"dưới một người", re.I), "Dị Nhân Chi Hạ"),
    (re.compile(r"dưới người lạ", re.I), "Dị Nhân Chi Hạ"),
    (re.compile(r"\s+([,.:;!?])"), r"\1"),
    (re.compile(r"\s{2,}"), " "),
]


class GlossaryManager:
    """Manages built-in and user-editable Hidden Ones Vietnamese glossary."""

    def __init__(self, user_path: Path = USER_GLOSSARY_PATH) -> None:
        self.user_path = user_path
        self.user_terms: dict[str, str] = {}
        self.load_user_glossary()

    def load_user_glossary(self) -> None:
        if self.user_path.exists():
            try:
                data = json.loads(self.user_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    self.user_terms = {str(k).strip(): str(v).strip() for k, v in data.items() if str(k).strip()}
            except (OSError, json.JSONDecodeError):
                self.user_terms = {}

    def save_user_glossary(self) -> None:
        self.user_path.parent.mkdir(parents=True, exist_ok=True)
        self.user_path.write_text(
            json.dumps(self.user_terms, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def set_user_terms(self, terms: dict[str, str]) -> None:
        self.user_terms = {k.strip(): v.strip() for k, v in terms.items() if k.strip() and v.strip()}
        self.save_user_glossary()

    def exact_lookup(self, text: str) -> str | None:
        cleaned = text.strip()
        if not cleaned:
            return None
        # Check user glossary first
        if cleaned in self.user_terms:
            return self.user_terms[cleaned]
        if cleaned in EXACT_UI_GLOSSARY:
            return EXACT_UI_GLOSSARY[cleaned]
        if cleaned in LORE_TERMS:
            return LORE_TERMS[cleaned]

        # Also handle simple trailing punctuation like "设置：" or "开始游戏!"
        stripped = cleaned.rstrip("：:！!。.")
        suffix = cleaned[len(stripped):]
        if stripped and stripped != cleaned:
            hit = self.user_terms.get(stripped) or EXACT_UI_GLOSSARY.get(stripped) or LORE_TERMS.get(stripped)
            if hit:
                norm_suffix = suffix.replace("：", ":").replace("！", "!").replace("。", ".")
                return f"{hit}{norm_suffix}"
        return None

    def find_matching_lore(self, text: str) -> list[tuple[str, str]]:
        """Return matching lore/user terms sorted longest-first for AI prompts or token protection."""
        merged = {**LORE_TERMS, **self.user_terms}
        matches = [(zh, vi) for zh, vi in merged.items() if zh in text]
        matches.sort(key=lambda pair: len(pair[0]), reverse=True)
        return matches

    def protect_terms(self, text: str) -> tuple[str, dict[str, str]]:
        """Replace lore proper nouns with MT-safe uppercase alphanumeric placeholders."""
        matches = self.find_matching_lore(text)
        if not matches:
            return text, {}
        protected = text
        mapping: dict[str, str] = {}
        idx = 0
        for zh, vi in matches:
            if zh in protected:
                token = f"ZXQ{idx}X"
                idx += 1
                protected = protected.replace(zh, token)
                mapping[token] = vi
        return protected, mapping

    def restore_and_polish(self, translated: str, mapping: dict[str, str]) -> str:
        out = translated
        for token, vi in mapping.items():
            # Handle occasional whitespace or case changes by MT
            pattern = re.compile(rf"\b{re.escape(token)}\b", re.IGNORECASE)
            out = pattern.sub(vi, out)
        for pat, repl in POST_FIX_PATTERNS:
            out = pat.sub(repl, out)
        return out.strip()
