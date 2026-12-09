import customtkinter as ctk

# Paleta adaptativa (Claro, Escuro) para CustomTkinter
COLORS = {
    "bg_canvas": ("#F1F5F9", "#0B1120"),
    "bg_sidebar": ("#FFFFFF", "#111827"),
    "bg_card": ("#FFFFFF", "#172033"),
    "bg_subtle": ("#F8FAFC", "#1E293B"),
    "border": ("#E2E8F0", "#293548"),
    "text_primary": ("#0F172A", "#F8FAFC"),
    "text_secondary": ("#475569", "#94A3B8"),
    "text_muted": ("#64748B", "#64748B"),
    "accent": ("#2563EB", "#3B82F6"),
    "accent_hover": ("#1D4ED8", "#2563EB"),
    "success": ("#16A34A", "#22C55E"),
    "success_hover": ("#15803D", "#16A34A"),
    "warning": ("#D97706", "#F59E0B"),
    "warning_hover": ("#B45309", "#D97706"),
    "danger": ("#DC2626", "#EF4444"),
    "danger_hover": ("#B91C1C", "#DC2626"),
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
