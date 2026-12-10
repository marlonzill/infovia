import customtkinter as ctk

# Paleta adaptativa (Claro, Escuro) para CustomTkinter
COLORS = {
    "bg_canvas": ("#F8FAFC", "#020617"),
    "bg_sidebar": ("#FFFFFF", "#0F172A"),
    "bg_card": ("#FFFFFF", "#0F172A"),
    "bg_subtle": ("#F1F5F9", "#1E293B"),
    "border": ("#E2E8F0", "#1E293B"),
    "text_primary": ("#0F172A", "#F8FAFC"),
    "text_secondary": ("#475569", "#94A3B8"),
    "text_muted": ("#64748B", "#64748B"),
    "accent": ("#2563EB", "#2563EB"),
    "accent_hover": ("#1D4ED8", "#1D4ED8"),
    "nav_active_bg": ("#EFF6FF", "#172554"),
    "nav_active_text": ("#1D4ED8", "#93C5FD"),
    "nav_active_border": ("#BFDBFE", "#1E3A8A"),
    "success": ("#16A34A", "#16A34A"),
    "success_hover": ("#15803D", "#15803D"),
    "warning": ("#D97706", "#D97706"),
    "warning_hover": ("#B45309", "#B45309"),
    "danger": ("#DC2626", "#DC2626"),
    "danger_hover": ("#B91C1C", "#B91C1C"),
    "log_bg": ("#0F172A", "#090D16"),
    "log_text": ("#E2E8F0", "#E2E8F0"),
}

FONTS = {
    "title": ("Segoe UI", 22, "bold"),
    "heading": ("Segoe UI", 15, "bold"),
    "subheading": ("Segoe UI", 13, "bold"),
    "body": ("Segoe UI", 13),
    "body_bold": ("Segoe UI", 13, "bold"),
    "caption": ("Segoe UI", 11),
    "mono": ("Consolas", 11),
    "metric": ("Segoe UI", 22, "bold"),
}


def aplicar_tema(modo: str = "Dark"):
    ctk.set_appearance_mode(modo)
    ctk.set_default_color_theme("blue")
