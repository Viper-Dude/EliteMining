"""Prospector overlay: chooses the standard or enhanced overlay and formats the enhanced text
(moved from prospector_panel.py). Mixed into ProspectorPanel."""

import logging

try:
    from localization import t, get_material
except Exception:
    def t(key, **kwargs):
        return key
    def get_material(name):
        return name

log = logging.getLogger("prospector_panel")


class ProspectorOverlayMixin:
    def _show_prospector_overlay_or_standard(self, standard_msg: str, panel_summary: str, materials_txt: str, content_txt: str, core_material: str = ""):
        """
        Show overlay based on mode setting.
        
        STANDARD MODE: Shows simple text only when TTS triggers
        ENHANCED MODE: Shows game-style format every prospector fire
        
        Args:
            standard_msg: TTS message (may be empty if nothing triggered)
            panel_summary: Filtered materials (above threshold only)
            materials_txt: ALL materials (unfiltered)
            content_txt: Content and remaining text
            core_material: Core/motherlode material name if detected (empty string if not)
        """
        from config import _load_cfg
        cfg = _load_cfg()
        overlay_mode = cfg.get("overlay_mode", "enhanced")
        show_all = cfg.get("prospector_show_all", False)
        log.debug(f"[OVERLAY] prospector overlay request: mode={overlay_mode}, show_all={show_all}, "
                 f"overlay_enabled={getattr(self.text_overlay, 'overlay_enabled', None)}")

        # The VR window shows every result, whatever the overlay mode and even with the overlays off
        vr_window = getattr(self.main_app, 'vr_window', None)
        if vr_window is not None:
            try:
                vr_window.show_prospector(self._enhanced_overlay_text(show_all, panel_summary, materials_txt, content_txt, core_material))
            except Exception:
                log.exception("[OVERLAY] prospector result for the VR window failed")

        try:
            self._dispatch_prospector_overlay(overlay_mode, show_all, standard_msg, panel_summary, materials_txt, content_txt, core_material)
        except Exception:
            log.exception("[OVERLAY] prospector overlay failed")

    def _dispatch_prospector_overlay(self, overlay_mode, show_all, standard_msg, panel_summary, materials_txt, content_txt, core_material):
        if overlay_mode == "enhanced":
            # ENHANCED MODE: Always show overlay with game-style format
            self.text_overlay.show_message(
                self._enhanced_overlay_text(show_all, panel_summary, materials_txt, content_txt, core_material))
        else:
            # STANDARD MODE: Only show when TTS triggered
            if standard_msg:
                self.text_overlay.show_message(standard_msg)

    def _enhanced_overlay_text(self, show_all, panel_summary, materials_txt, content_txt, core_material) -> str:
        if show_all:
            # Show ALL materials (unfiltered)
            return self._format_enhanced_overlay_ex(materials_txt, content_txt, core_material)
        # Show only materials above threshold (filtered) - use panel_summary
        return self._format_enhanced_overlay(panel_summary, core_material)

    def _format_enhanced_overlay(self, panel_summary: str, core_material: str = "") -> str:
        """
        Format panel_summary text in Elite Dangerous game style.
        Input: "Low — Bertrandite 16.2%, Indite 13.7% — Remaining 100.00%"
        Output format matching game:
        LIMPET (PROSPECTOR)
        
        MINERALS REMAINING: 100%
        METHANOL MONOHYDRATE CRYSTALS 18%
        METHANE CLATHRATE 10.2%
        LIQUID OXYGEN 1.8%
        
        MATERIAL CONTENT: LOW
        CORE DETECTED: ALEXANDRITE  (if core asteroid)
        
        Args:
            panel_summary: Filtered materials summary string
            core_material: Core/motherlode material name if detected
        """
        import re
        
        log.debug(f"[Enhanced Overlay] Input: {panel_summary}")
        
        lines = [t('settings.overlay_limpet_prospector')]
        
        # Parse panel_summary by splitting on " — "
        parts = [p.strip() for p in panel_summary.split(" — ")]
        log.debug(f"[Enhanced Overlay] Parts: {parts}")
        
        content = ""
        materials_text = ""
        remaining = "100%"
        
        # Identify parts
        for part in parts:
            if "Remaining" in part:
                remaining = part.replace("Remaining ", "").strip()
            elif part.lower() in ["low", "medium", "high"]:  # Exact match only, not substring
                content = part
            else:
                materials_text = part
        
        print(f"[Enhanced Overlay] Materials text: {materials_text}")
        print(f"[Enhanced Overlay] Content: {content}")
        print(f"[Enhanced Overlay] Remaining: {remaining}")
        
        # Add remaining first
        if "Depleted" in remaining:
            lines.append(f"{t('settings.overlay_minerals_remaining')} {t('settings.overlay_depleted')}")
        else:
            lines.append(f"{t('settings.overlay_minerals_remaining')} {remaining}")
        
        # Parse materials: "Bertrandite 16.2%, Indite 13.7%"
        # Materials are separated by ", " (comma space)
        # Split by ", " then parse each material entry
        if materials_text and "No materials" not in materials_text:
            # Split by comma to get individual materials
            material_entries = materials_text.split(", ")
            log.debug(f"[Enhanced Overlay] Material entries: {material_entries}")
            
            for entry in material_entries:
                # Each entry is like "Bertrandite 16.2%" or "Methanol Monohydrate Crystals 18%"
                # Split from the right to get the percentage
                match = re.match(r'^(.+?)\s+(\d+(?:\.\d+)?)%$', entry.strip())
                if match:
                    material_name = match.group(1)
                    percentage = match.group(2)
                    # Translate material name to current language
                    localized_name = get_material(material_name)
                    lines.append(f"{localized_name.upper()} {percentage}%")
                    log.debug(f"[Enhanced Overlay] Added: {localized_name.upper()} {percentage}%")
        
        # Add content at the end
        if content:
            lines.append(f"{t('settings.overlay_material_content')} {content.upper()}")
        
        # Add core detected line if motherlode present (matching game format)
        if core_material:
            localized_core = get_material(core_material)
            lines.append(f"{t('settings.overlay_core_detected')} {localized_core.upper()}")
        
        result = "\n".join(lines)
        print(f"[Enhanced Overlay] Output lines count: {len(lines)}")
        print(f"[Enhanced Overlay] Output repr: {repr(result)}")
        return result

    def _format_enhanced_overlay_ex(self, materials_txt: str, content_txt: str, core_material: str = "") -> str:
        """
        Format materials and content separately for enhanced overlay (show_all mode).
        
        Args:
            materials_txt: "Water 5.8%, Liquid Oxygen 7.1%, Lithium Hydroxide 4.9%"
            content_txt: "Low — Remaining 100.00%"
            core_material: Core/motherlode material name if detected
        """
        import re
        
        log.debug(f"[Enhanced Overlay EX] Materials: {materials_txt}")
        log.debug(f"[Enhanced Overlay EX] Content: {content_txt}")
        
        lines = [t('settings.overlay_limpet_prospector')]
        
        # Parse content_txt to extract content and remaining
        content = ""
        remaining = "100%"
        
        if content_txt:
            parts = [p.strip() for p in content_txt.split(" — ")]
            for part in parts:
                if "Remaining" in part:
                    remaining = part.replace("Remaining ", "").strip()
                elif part.lower() in ["low", "medium", "high"]:  # Exact match only, not substring
                    content = part
        
        # Add remaining first
        if "Depleted" in remaining:
            lines.append(f"{t('settings.overlay_minerals_remaining')} {t('settings.overlay_depleted')}")
        else:
            lines.append(f"{t('settings.overlay_minerals_remaining')} {remaining}")
        
        # Parse materials
        if materials_txt and "No materials" not in materials_txt:
            material_entries = materials_txt.split(", ")
            
            for entry in material_entries:
                match = re.match(r'^(.+?)\s+(\d+(?:\.\d+)?)%$', entry.strip())
                if match:
                    material_name = match.group(1)
                    percentage = match.group(2)
                    # Translate material name to current language
                    localized_name = get_material(material_name)
                    lines.append(f"{localized_name.upper()} {percentage}%")
        
        # Add content at the end
        if content:
            lines.append(f"{t('settings.overlay_material_content')} {content.upper()}")
        
        # Add core detected line if motherlode present (matching game format)
        if core_material:
            localized_core = get_material(core_material)
            lines.append(f"{t('settings.overlay_core_detected')} {localized_core.upper()}")
        
        result = "\n".join(lines)
        log.debug(f"[Enhanced Overlay EX] Output:\n{result}")
        return result
