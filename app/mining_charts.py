#!/usr/bin/env python3
"""
Mining Analytics Charts Module
Provides real-time graphical analysis for mining statistics
"""
from ui.theme import modern_color

import json
import os
import sys
from datetime import datetime

# Import localization
try:
    from localization import t
except ImportError:
    def t(key, **kwargs):
        return key  # Fallback to key if localization not available

# matplotlib and numpy (about 0.5 s) load when the first panel is built, not at import,
# so importing this module before the splash stays cheap. See _load_matplotlib().
MATPLOTLIB_AVAILABLE = False
_matplotlib_loaded = False
plt = None
mdates = None
np = None

# Dummy classes in case matplotlib is missing
class Figure:
    pass
class FigureCanvasTkAgg:
    def __init__(self, *args, **kwargs):
        pass

import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from datetime import datetime, timedelta


# Minimal numpy substitute for basic operations
class MockNumpy:
    @staticmethod
    def array(data):
        return data
    @staticmethod
    def arange(*args):
        if len(args) == 1:
            return list(range(args[0]))
        elif len(args) == 2:
            return list(range(args[0], args[1]))
        else:
            return list(range(args[0], args[1], args[2]))
import csv
import os
from typing import Dict, List, Any, Optional
from mining_statistics import SessionAnalytics, YIELD_BUCKETS
from config import scaled_font

YIELD_BUCKET_COLORS = {'none': '#6E6E6E', 'under_10': '#4F7A8C', '10_20': '#20B2AA', '20_30': '#3CB371',
                       '30_40': '#9ACD32', '40_up': '#FF8C00', 'core': '#FFD700'}

# Localization
try:
    from localization import t
except Exception:
    def t(key, **kwargs):
        return key


def _load_matplotlib():
    """Import matplotlib (TkAgg) and numpy once; returns MATPLOTLIB_AVAILABLE."""
    global MATPLOTLIB_AVAILABLE, _matplotlib_loaded, plt, mdates, np, Figure, FigureCanvasTkAgg
    if _matplotlib_loaded:
        return MATPLOTLIB_AVAILABLE
    _matplotlib_loaded = True
    try:
        import matplotlib
        matplotlib.use('TkAgg')  # Set backend before importing pyplot
        import matplotlib.pyplot as _plt
        import matplotlib.dates as _mdates
        from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg as _FigureCanvasTkAgg
        from matplotlib.figure import Figure as _Figure
        plt, mdates, Figure, FigureCanvasTkAgg = _plt, _mdates, _Figure, _FigureCanvasTkAgg
        MATPLOTLIB_AVAILABLE = True
    except ImportError as e:
        print(f"Warning: matplotlib not available: {e}")
        MATPLOTLIB_AVAILABLE = False
    try:
        import numpy as _np
        np = _np
    except ImportError:
        np = MockNumpy()
    return MATPLOTLIB_AVAILABLE


class MiningChartsPanel:
    """Panel containing live mining analytics charts"""
    
    def __init__(self, parent: tk.Widget, session_analytics: SessionAnalytics, main_app=None):
        _load_matplotlib()
        self.parent = parent
        self.session_analytics = session_analytics
        self.main_app = main_app
        
        # Create main frame
        self.frame = ttk.Frame(parent, padding=8)
        
        # Detect theme for chart colors
        try:
            from config import load_theme
            self.current_theme = load_theme()
        except Exception:
            self.current_theme = "dark"
        
        # Set background colors based on theme
        if self.current_theme == "elite_orange":
            self.chart_bg = '#1e1e1e'  # Dark gray background for orange theme
            self.chart_face = '#1e1e1e'
        elif self.current_theme in ("modern", "modern_slate", "modern_orange"):
            self.chart_bg = modern_color('#14171B')
            self.chart_face = modern_color('#1D2228')
        else:
            self.chart_bg = '#2b2b2b'
            self.chart_face = '#1e1e1e'
        
        # Chart colors for different materials - distinct colors for each mineral
        self.material_colors = {
            # High value minerals
            'Platinum': '#E5E4E2',      # Platinum gray
            'Painite': '#FF4500',       # Orange-red
            'Low Temperature Diamonds': '#00BFFF',  # Deep sky blue
            'Void Opals': '#9400D3',    # Dark violet
            'Alexandrite': '#50C878',   # Emerald green
            'Grandidierite': '#40E0D0', # Turquoise
            'Musgravite': '#FF69B4',    # Hot pink
            'Benitoite': '#1E90FF',     # Dodger blue
            'Serendibite': '#32CD32',   # Lime green
            'Monazite': '#FFD700',      # Gold
            'Rhodplumsite': '#DC143C',  # Crimson
            
            # Common minerals
            'Osmium': '#4169E1',        # Royal blue
            'Gold': '#FFD700',          # Gold
            'Silver': '#C0C0C0',        # Silver
            'Palladium': '#CED0DD',     # Light gray
            'Bromellite': '#00FF7F',    # Spring green
            'Bertrandite': '#DEB887',   # Burlywood
            'Indite': '#8A2BE2',        # Blue violet
            'Gallite': '#20B2AA',       # Light sea green
            'Coltan': '#D2691E',        # Chocolate brown
            
            # Fuel/Carrier minerals
            'Tritium': '#FF6347',       # Tomato red
            
            # Other minerals
            'Cobalt': '#0047AB',        # Cobalt blue
            'Praseodymium': '#98FB98',  # Pale green
            'Samarium': '#F0E68C',      # Khaki
            'Uraninite': '#ADFF2F',     # Green yellow
            
            # Fallback
            'Default': '#00CED1'        # Dark turquoise
        }
        
        self._charts_dirty = True
        self._chart_refresh_id = None
        self._create_charts()
        self.frame.bind('<Map>', self._on_map, add='+')
        
    def _create_charts(self):
        """Create the chart widgets"""
        
        if not MATPLOTLIB_AVAILABLE:
            # Create a placeholder when matplotlib is not available
            placeholder_frame = ttk.Frame(self.frame)
            placeholder_frame.pack(fill='both', expand=True, padx=10, pady=10)
            
            label = ttk.Label(placeholder_frame, 
                            text=t('graphs.charts_not_available') + "\n"
                                 "Charts functionality is disabled in this build",
                            justify='center',
                            font=scaled_font(9))
            label.pack(expand=True)
            return
        
        # Configure button styling to prevent white hover issue
        style = ttk.Style()
        
        # Create custom button style for ALL buttons
        style.configure("Charts.TButton",
                       background="#404040",
                       foreground="#e6e6e6",
                       borderwidth=1,
                       focuscolor="none",
                       relief="raised")
        
        # Create custom checkbutton style  
        style.configure("Charts.TCheckbutton",
                       background="#1e1e1e",
                       foreground="#e6e6e6",
                       focuscolor="none")
        
        # Configure hover and active states for buttons
        style.map("Charts.TButton",
                 background=[('active', '#505050'),   # Darker gray on hover
                            ('pressed', '#303030')],   # Even darker when pressed
                 foreground=[('active', '#ffffff'),   # White text on hover
                            ('pressed', '#ffffff'),    # White text when pressed
                            ('disabled', '#888888')])  # Gray text when disabled
        
        # Configure hover and active states for checkbuttons
        style.map("Charts.TCheckbutton",
                 background=[('active', '#2e2e2e'),   # Slightly lighter on hover
                            ('pressed', '#1a1a1a')],   # Darker when pressed
                 foreground=[('active', '#ffffff'),   # White text on hover
                            ('pressed', '#ffffff'),    # White text when pressed
                            ('disabled', '#888888')])  # Gray text when disabled
        
        # Controls frame with export buttons (ALWAYS at top for visibility)
        controls_frame = ttk.Frame(self.frame)
        controls_frame.pack(fill="x", side="top", pady=(0, 5))
        controls_frame.pack_propagate(False)  # Prevent frame from shrinking
        controls_frame.configure(height=45)  # Larger height for better-sized buttons
        
        # Left side: Chart controls
        chart_controls = ttk.Frame(controls_frame)
        chart_controls.pack(side="left", fill="x", expand=True)
        
        # Right side: Export controls (always visible) - BALANCED SIZE
        export_controls = ttk.Frame(controls_frame)
        export_controls.pack(side="right")
        
        # Better sized export buttons with custom styling - NO MORE WHITE HOVER!
        export_charts_btn = ttk.Button(export_controls, text="📸 " + t('graphs.export_png'), command=self.export_charts_png, 
                                     width=7, style="Charts.TButton")
        export_charts_btn.pack(side="left", padx=(0, 3))
        
        # Note: CSV/data export removed for Mining Analytics (not needed)
        export_all_btn = ttk.Button(export_controls, text="💾 " + t('graphs.export_all'), command=self.export_charts_png, 
                      width=6, style="Charts.TButton")
        export_all_btn.pack(side="left")

        # Store export buttons for tooltip setup later
        self.export_charts_btn = export_charts_btn
        self.export_all_btn = export_all_btn
        
        # Charts container with notebook for tabs (BELOW controls)
        charts_notebook = ttk.Notebook(self.frame)
        charts_notebook.pack(fill="both", expand=True)
        
        # Timeline Chart Tab - SMALLER size for better visibility
        timeline_frame = tk.Frame(charts_notebook, bg=self.chart_bg, padx=5, pady=5)
        charts_notebook.add(timeline_frame, text=t('graphs.yield_timeline'))
        
        self.timeline_fig = Figure(figsize=(7, 3), dpi=100, facecolor=self.chart_bg)
        self.timeline_ax = self.timeline_fig.add_subplot(111, facecolor=self.chart_face)
        self.timeline_canvas = FigureCanvasTkAgg(self.timeline_fig, timeline_frame)
        self.timeline_canvas.get_tk_widget().configure(bg=self.chart_bg, highlightthickness=0)
        self.timeline_canvas.get_tk_widget().pack(fill="both", expand=True)
        
        # Bar Chart Tab - SMALLER size for better visibility
        bar_frame = tk.Frame(charts_notebook, bg=self.chart_bg, padx=5, pady=5)
        charts_notebook.add(bar_frame, text=t('graphs.minerals_comparison'))
        
        self.bar_fig = Figure(figsize=(5, 3), dpi=100, facecolor=self.chart_bg)
        self.bar_ax = self.bar_fig.add_subplot(111, facecolor=self.chart_face)
        self.bar_canvas = FigureCanvasTkAgg(self.bar_fig, bar_frame)
        self.bar_canvas.get_tk_widget().configure(bg=self.chart_bg, highlightthickness=0)
        self.bar_canvas.get_tk_widget().pack(fill="both", expand=True)
        
        dist_frame = tk.Frame(charts_notebook, bg=self.chart_bg, padx=5, pady=5)
        charts_notebook.add(dist_frame, text=t('graphs.yield_distribution'))
        self.dist_fig = Figure(figsize=(5, 3), dpi=100, facecolor=self.chart_bg)
        self.dist_ax = self.dist_fig.add_subplot(111, facecolor=self.chart_face)
        self.dist_canvas = FigureCanvasTkAgg(self.dist_fig, dist_frame)
        self.dist_canvas.get_tk_widget().configure(bg=self.chart_bg, highlightthickness=0)
        self.dist_canvas.get_tk_widget().pack(fill="both", expand=True)
        self.dist_frame = dist_frame
        # Matplotlib applies the screen scaling only when the tab is first shown, after its own resize,
        # which leaves the figure too large; resize again once the scaling has settled.
        dist_frame.bind("<Configure>", self._on_dist_frame_configure)

        # Store frame references for resize handling
        self.timeline_frame = timeline_frame
        self.bar_frame = bar_frame
        
        # Bind Configure event to resize charts when container changes
        timeline_frame.bind("<Configure>", self._on_timeline_frame_configure)
        bar_frame.bind("<Configure>", self._on_bar_frame_configure)
        
        # Schedule initial resize after window is fully displayed
        self.frame.after(100, self._force_initial_resize)
        
        # Initialize charts
        self._setup_chart_styles()
        self.refresh_charts()
    
    def _setup_chart_styles(self):
        """Setup dark theme styling for charts"""
        
        # Configure matplotlib to use normal font weight by default
        plt.rcParams.update({
            'font.weight': 'normal',
            'axes.labelweight': 'normal',
            'axes.titleweight': 'normal'
        })
        
        # Timeline chart styling
        self.timeline_ax.set_facecolor(self.chart_face)
        self.timeline_ax.tick_params(colors='white', which='both', labelsize=9)
        self.timeline_ax.spines['bottom'].set_color('white')
        self.timeline_ax.spines['top'].set_color('white')
        self.timeline_ax.spines['left'].set_color('white')
        self.timeline_ax.spines['right'].set_color('white')
        self.timeline_ax.xaxis.label.set_color('white')
        self.timeline_ax.yaxis.label.set_color('white')
        self.timeline_ax.title.set_color('white')
        
        # Bar chart styling
        self.bar_ax.set_facecolor(self.chart_face)
        self.bar_ax.tick_params(colors='white', which='both', labelsize=9)
        self.bar_ax.spines['bottom'].set_color('white')
        self.bar_ax.spines['top'].set_color('white')
        self.bar_ax.spines['left'].set_color('white')
        self.bar_ax.spines['right'].set_color('white')
        self.bar_ax.xaxis.label.set_color('white')
        self.bar_ax.yaxis.label.set_color('white')
        self.bar_ax.title.set_color('white')
    
    def _force_initial_resize(self):
        """Force charts to resize properly on initial display"""
        if not MATPLOTLIB_AVAILABLE:
            return
        try:
            # Get the current size of the frames and resize figures accordingly
            self._resize_figure_to_frame(self.timeline_frame, self.timeline_fig, self.timeline_canvas)
            self._resize_figure_to_frame(self.bar_frame, self.bar_fig, self.bar_canvas)
            self._resize_figure_to_frame(self.dist_frame, self.dist_fig, self.dist_canvas)
        except Exception as e:
            print(f"[Charts] Initial resize error: {e}")
    
    def _resize_figure_to_frame(self, frame, fig, canvas):
        """Resize a matplotlib figure to fit its container frame"""
        try:
            frame.update_idletasks()
            width = frame.winfo_width()
            height = frame.winfo_height()
            
            # Only resize if we have valid dimensions (> 1 pixel)
            if width > 50 and height > 50:
                # Convert pixels to inches (matplotlib uses inches)
                dpi = fig.get_dpi()
                fig.set_size_inches(width / dpi, height / dpi)
                canvas.draw_idle()
        except Exception:
            pass
    
    def _on_timeline_frame_configure(self, event=None):
        """Handle timeline frame resize"""
        if not MATPLOTLIB_AVAILABLE:
            return
        # Use after_idle to debounce rapid resize events
        if hasattr(self, '_timeline_resize_pending'):
            return
        self._timeline_resize_pending = True
        self.frame.after(50, self._do_timeline_resize)
    
    def _do_timeline_resize(self):
        """Perform the actual timeline resize"""
        self._timeline_resize_pending = False
        self._resize_figure_to_frame(self.timeline_frame, self.timeline_fig, self.timeline_canvas)
    
    def _on_bar_frame_configure(self, event=None):
        """Handle bar chart frame resize"""
        if not MATPLOTLIB_AVAILABLE:
            return
        # Use after_idle to debounce rapid resize events
        if hasattr(self, '_bar_resize_pending'):
            return
        self._bar_resize_pending = True
        self.frame.after(50, self._do_bar_resize)
    
    def _do_bar_resize(self):
        """Perform the actual bar chart resize"""
        self._bar_resize_pending = False
        self._resize_figure_to_frame(self.bar_frame, self.bar_fig, self.bar_canvas)
    
    def _on_dist_frame_configure(self, event=None):
        if not MATPLOTLIB_AVAILABLE or getattr(self, '_dist_resize_pending', False):
            return
        self._dist_resize_pending = True
        self.frame.after(50, self._do_dist_resize)

    def _do_dist_resize(self):
        self._dist_resize_pending = False
        widget = self.dist_canvas.get_tk_widget()
        self._resize_figure_to_frame(widget, self.dist_fig, self.dist_canvas)

    def _get_material_color(self, material_name: str) -> str:
        """Get color for a material"""
        return self.material_colors.get(material_name, self.material_colors['Default'])
    
    def _on_map(self, event):
        if event.widget is self.frame and self._charts_dirty:
            self.update_charts()

    def update_charts(self):
        if not MATPLOTLIB_AVAILABLE:
            return
        self._charts_dirty = True
        if self.frame.winfo_viewable() and self._chart_refresh_id is None:
            self._chart_refresh_id = self.frame.after(100, self._refresh_visible_charts)

    def _refresh_visible_charts(self):
        self._chart_refresh_id = None
        if self._charts_dirty and self.frame.winfo_viewable():
            self.refresh_charts()

    def refresh_charts(self):
        """Refresh both charts with latest data"""
        if not MATPLOTLIB_AVAILABLE:
            return
        try:
            self._update_timeline_chart()
            self._update_bar_chart()
            self._update_distribution_chart()
            self._charts_dirty = False
        except Exception as e:
            print(f"Error refreshing charts: {e}")
    
    def _update_timeline_chart(self):
        """Update the yield timeline chart"""
        self.timeline_ax.clear()
        self._setup_timeline_style()
        
        # Get material statistics
        materials = self.session_analytics.get_tracked_materials()
        
        if not materials:
            self.timeline_ax.text(0.5, 0.5, t('graphs.no_data_yield'), 
                                 transform=self.timeline_ax.transAxes, ha='center', va='center',
                                 fontsize=12, color='gray', style='italic')
            self.timeline_canvas.draw()
            return
        
        # Plot yield timeline for each material
        for material in materials:
            stats = self.session_analytics.get_material_statistics(material)
            if stats and stats.finds:
                # Extract data points
                times = [find.timestamp for find in stats.finds]
                percentages = [find.percentage for find in stats.finds]
                
                # Convert to relative time (minutes from start)
                if times:
                    start_time = times[0]
                    relative_times = [(t - start_time).total_seconds() / 60 for t in times]
                    
                    color = self._get_material_color(material)
                    self.timeline_ax.plot(relative_times, percentages, 
                                        marker='o', markersize=4, linewidth=2,
                                        label=material, color=color, alpha=0.8)
        
        self.timeline_ax.set_xlabel('Time (minutes from session start)', fontweight='normal', fontsize=10)
        self.timeline_ax.set_ylabel('Yield (%)', fontweight='normal', fontsize=10)
        self.timeline_ax.set_title('Mining Yield Timeline', fontweight='normal', fontsize=12)
        
        if materials:
            # Position legend outside the plot area (to the right)
            legend = self.timeline_ax.legend(bbox_to_anchor=(1.02, 1), loc='upper left', 
                                           facecolor='#2b2b2b', edgecolor='white', fontsize=10,
                                           labelcolor='white')
            for text in legend.get_texts():
                text.set_fontweight('normal')
                text.set_color('white')
            self.timeline_ax.grid(True, alpha=0.3, color='gray')
        
        # Adjust layout to prevent label cutoff and accommodate external legend
        self.timeline_fig.subplots_adjust(bottom=0.15, top=0.90, left=0.12, right=0.75)
        self.timeline_canvas.draw()
    
    def _update_bar_chart(self):
        """Update the material comparison bar chart"""
        self.bar_ax.clear()
        self._setup_bar_style()
        
        # Get summary data
        summary_data = self.session_analytics.get_live_summary()
        
        if not summary_data:
            self.bar_ax.text(0.5, 0.5, t('graphs.no_data_comparison'), 
                           transform=self.bar_ax.transAxes, ha='center', va='center',
                           fontsize=12, color='gray', style='italic')
            self.bar_canvas.draw()
            return
        
        # Prepare data for bar chart
        materials = list(summary_data.keys())
        avg_yields = [summary_data[mat]['avg_percentage'] or 0.0 for mat in materials]
        best_yields = [summary_data[mat]['best_percentage'] or 0.0 for mat in materials]
        colors = [self._get_material_color(mat) for mat in materials]
        
        # Create grouped bar chart with distinct colors for Average vs Best
        x = np.arange(len(materials))
        width = 0.35
        
        # Use distinct colors: Teal/Cyan for Average, Orange for Best (more contrast)
        avg_bar_color = '#20B2AA'   # Light sea green/teal for Average %
        best_bar_color = '#ff8c00'  # Orange for Best % (matches theme)
        
        bars1 = self.bar_ax.bar(x - width/2, avg_yields, width, label='Average %', 
                               color=avg_bar_color, alpha=0.9, edgecolor='white', linewidth=0.5)
        bars2 = self.bar_ax.bar(x + width/2, best_yields, width, label='Best %', 
                               color=best_bar_color, alpha=0.9, edgecolor='white', linewidth=0.5)
        
        # Add value labels on bars with improved spacing
        for bar in bars1:
            height = bar.get_height()
            if height > 0:
                # Position Average % labels with more spacing
                self.bar_ax.text(bar.get_x() + bar.get_width()/2., height + 1.0,
                               f'{height:.1f}%', ha='center', va='bottom', 
                               fontsize=8, color='lightgray', fontweight='normal')
        
        for bar in bars2:
            height = bar.get_height()
            if height > 0:
                # Position Best % labels higher to avoid overlap
                self.bar_ax.text(bar.get_x() + bar.get_width()/2., height + 1.0,
                               f'{height:.1f}%', ha='center', va='bottom',
                               fontsize=8, color='white', fontweight='normal')
        
        self.bar_ax.set_xlabel('Minerals', fontweight='normal', fontsize=10)
        self.bar_ax.set_ylabel('Yield (%)', fontweight='normal', fontsize=10)
        self.bar_ax.set_title('Minerals Yield Comparison', fontweight='normal', fontsize=12)
        
        # Set Y-axis limits to provide space for labels above bars
        max_yield = max(max(best_yields) if best_yields else 0, max(avg_yields) if avg_yields else 0)
        self.bar_ax.set_ylim(0, max_yield + 8)  # Add 8% padding above highest bar
        
        self.bar_ax.set_xticks(x)
        self.bar_ax.set_xticklabels(materials, rotation=15, ha='right', fontsize=9, fontweight='normal')
        
        # Create custom legend with the bar colors
        from matplotlib.patches import Patch
        legend_elements = [
            Patch(facecolor=avg_bar_color, edgecolor='white', label='Average %'),
            Patch(facecolor=best_bar_color, edgecolor='white', label='Best %')
        ]
        
        # Position legend outside the plot area (to the right)
        legend = self.bar_ax.legend(handles=legend_elements, bbox_to_anchor=(1.02, 1), loc='upper left', 
                                  facecolor=self.chart_bg, edgecolor='white', fontsize=10,
                                  labelcolor='white')
        for text in legend.get_texts():
            text.set_fontweight('normal')
            text.set_color('white')
        self.bar_ax.grid(True, alpha=0.3, color='gray', axis='y')
        
        # Adjust layout to prevent label cutoff and accommodate external legend
        self.bar_fig.subplots_adjust(bottom=0.30, top=0.82, left=0.12, right=0.75)
        self.bar_canvas.draw()
    
    def _update_distribution_chart(self):
        """How many asteroids held each combined % of the ticked minerals"""
        ax = self.dist_ax
        ax.clear()
        ax.set_facecolor(self.chart_face)
        ax.tick_params(colors='white', which='both')
        for spine in ax.spines.values():
            spine.set_color('white')
        ax.xaxis.label.set_color('white')
        ax.yaxis.label.set_color('white')
        ax.title.set_color('white')

        dist = self.session_analytics.get_yield_distribution()
        if not dist['total']:
            ax.text(0.5, 0.5, t('graphs.no_data_distribution'), transform=ax.transAxes, ha='center', va='center',
                    fontsize=12, color='gray', style='italic')
            self.dist_canvas.draw()
            return

        keys = [k for k in YIELD_BUCKETS if k != 'core' or dist['counts']['core']]
        counts = [dist['counts'][k] for k in keys]
        x = np.arange(len(keys))
        bars = ax.bar(x, counts, 0.6, color=[YIELD_BUCKET_COLORS[k] for k in keys], alpha=0.9,
                      edgecolor='white', linewidth=0.5)
        for bar, count in zip(bars, counts):
            if count:
                ax.text(bar.get_x() + bar.get_width() / 2., count, f"{count} ({count * 100 / dist['total']:.0f}%)",
                        ha='center', va='bottom', fontsize=8, color='white')
        ax.set_xticks(x)
        ax.set_xticklabels([t(f'graphs.yield_bucket_{k}') for k in keys], fontsize=9)
        ax.set_xlabel(t('graphs.distribution_xlabel'), fontsize=10)
        ax.set_ylabel(t('graphs.distribution_ylabel'), fontsize=10)
        ax.set_ylim(0, max(counts) * 1.15 + 1)
        from matplotlib.ticker import MaxNLocator
        ax.yaxis.set_major_locator(MaxNLocator(integer=True))
        ax.set_title(t('graphs.distribution_title'), fontsize=12, pad=18)
        if dist['median'] is not None:
            ax.text(0.5, 1.01, t('graphs.distribution_summary', median=f"{dist['median']:.1f}",
                                 best=f"{dist['best']:.1f}", count=dist['total']),
                    transform=ax.transAxes, ha='center', va='bottom', fontsize=9, color='lightgray')
        ax.grid(True, alpha=0.3, color='gray', axis='y')
        self.dist_fig.subplots_adjust(bottom=0.22, top=0.82, left=0.10, right=0.97)
        self.dist_canvas.draw()

    def _setup_timeline_style(self):
        """Setup timeline chart styling"""
        self.timeline_ax.set_facecolor(self.chart_face)
        self.timeline_ax.tick_params(colors='white', which='both')
        for spine in self.timeline_ax.spines.values():
            spine.set_color('white')
        self.timeline_ax.xaxis.label.set_color('white')
        self.timeline_ax.yaxis.label.set_color('white')
        self.timeline_ax.title.set_color('white')
    
    def _setup_bar_style(self):
        """Setup bar chart styling"""
        self.bar_ax.set_facecolor(self.chart_face)
        self.bar_ax.tick_params(colors='white', which='both')
        for spine in self.bar_ax.spines.values():
            spine.set_color('white')
        self.bar_ax.xaxis.label.set_color('white')
        self.bar_ax.yaxis.label.set_color('white')
        self.bar_ax.title.set_color('white')
    
    def pack(self, **kwargs):
        """Pack the main frame"""
        self.frame.pack(**kwargs)
    
    def grid(self, **kwargs):
        """Grid the main frame"""
        self.frame.grid(**kwargs)
    
    def has_timeline_data(self):
        """Check if the timeline chart has actual data"""
        materials = self.session_analytics.get_tracked_materials()
        return bool(materials)  # If we have tracked materials, we have data
    
    def has_comparison_data(self):
        """Check if the comparison chart has actual data"""
        summary_data = self.session_analytics.get_live_summary()
        return bool(summary_data)  # If we have summary data, we have data

    def has_distribution_data(self):
        return bool(self.session_analytics.get_yield_distribution()['total'])

    def auto_save_graphs(self, session_system=None, session_body=None, session_timestamp=None):
        """Auto-save graphs to Reports/Mining Session/Graphs/ folder if data exists"""
        if not MATPLOTLIB_AVAILABLE:
            return False
            
        if self._charts_dirty:
            self.refresh_charts()

        # Only save if we have data
        has_timeline = self.has_timeline_data()
        has_comparison = self.has_comparison_data()
        has_distribution = self.has_distribution_data()

        if not has_timeline and not has_comparison and not has_distribution:
            return False  # No data to save
        
        try:
            # Use centralized path utility for consistency with other components
            from path_utils import get_reports_dir
            graphs_dir = os.path.join(get_reports_dir(), "Graphs")
            os.makedirs(graphs_dir, exist_ok=True)
            
            # Generate timestamp and filename components
            if session_timestamp:
                timestamp = session_timestamp
            else:
                timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            
            # Create session-specific filename prefix
            session_prefix = f"Session_{timestamp}"
            if session_system:
                # Clean system name for filename (remove invalid characters)
                clean_system = "".join(c for c in session_system if c.isalnum() or c in (' ', '-', '_')).strip()
                clean_system = clean_system.replace(' ', '_')
                session_prefix += f"_{clean_system}"
            if session_body:
                # Clean body name for filename  
                clean_body = "".join(c for c in session_body if c.isalnum() or c in (' ', '-', '_')).strip()
                clean_body = clean_body.replace(' ', '_')
                session_prefix += f"_{clean_body}"
            
            saved_files = []
            
            # Save timeline chart if it has data
            timeline_filename = None
            if has_timeline:
                timeline_filename = f"{session_prefix}_Timeline.png"
                timeline_path = os.path.join(graphs_dir, timeline_filename)
                self.timeline_fig.savefig(timeline_path, dpi=150, bbox_inches='tight',
                                        facecolor='#2b2b2b', edgecolor='none')
                saved_files.append(timeline_filename)
            
            # Save comparison chart if it has data
            comparison_filename = None
            if has_comparison:
                comparison_filename = f"{session_prefix}_Comparison.png"
                comparison_path = os.path.join(graphs_dir, comparison_filename)
                self.bar_fig.savefig(comparison_path, dpi=150, bbox_inches='tight',
                                   facecolor='#2b2b2b', edgecolor='none')
                saved_files.append(comparison_filename)

            distribution_filename = None
            if has_distribution:
                distribution_filename = f"{session_prefix}_Distribution.png"
                self.dist_fig.savefig(os.path.join(graphs_dir, distribution_filename), dpi=150, bbox_inches='tight',
                                      facecolor='#2b2b2b', edgecolor='none')
                saved_files.append(distribution_filename)

            # Create/update graph mappings JSON
            self._update_graph_mappings(session_prefix, timeline_filename, comparison_filename, distribution_filename)
            
            print(f"Auto-saved graphs: {', '.join(saved_files)} to {graphs_dir}")
            return True
            
        except Exception as e:
            print(f"Error auto-saving graphs: {e}")
            return False

    def _update_graph_mappings(self, session_id, timeline_filename, comparison_filename, distribution_filename=None):
        """Update the graph mappings JSON file"""
        try:
            # Use centralized path utility for consistency
            from path_utils import get_reports_dir
            mappings_file = os.path.join(get_reports_dir(), "Graphs", "graph_mappings.json")
            
            # Load existing mappings
            mappings = {}
            if os.path.exists(mappings_file):
                try:
                    with open(mappings_file, 'r', encoding='utf-8') as f:
                        mappings = json.load(f)
                except (json.JSONDecodeError, IOError):
                    mappings = {}
            
            # Add/update mapping for this session
            mappings[session_id] = {
                "timeline_graph": timeline_filename,
                "comparison_graph": comparison_filename,
                "distribution_graph": distribution_filename,
                "created": datetime.now().isoformat()
            }
            
            # Save updated mappings
            with open(mappings_file, 'w', encoding='utf-8') as f:
                json.dump(mappings, f, indent=2, ensure_ascii=False)
                
        except Exception as e:
            print(f"Warning: Could not update graph mappings: {e}")

    def export_charts_png(self):
        """Export both charts as PNG images"""
        if not MATPLOTLIB_AVAILABLE:
            messagebox.showwarning("Export Unavailable", 
                                 "Chart export is not available - matplotlib module not found")
            return
        try:
            # Ask user for directory
            export_dir = filedialog.askdirectory(
                title="Select folder to save charts",
                initialdir=os.path.expanduser("~/Desktop")
            )
            
            if not export_dir:
                return
            if self._charts_dirty:
                self.refresh_charts()
            
            # Generate timestamp for unique filenames
            timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            
            # Export timeline chart
            timeline_path = os.path.join(export_dir, f"Mining_Timeline_{timestamp}.png")
            self.timeline_fig.savefig(timeline_path, dpi=300, bbox_inches='tight', 
                                    facecolor='#2b2b2b', edgecolor='none')
            
            # Export bar chart
            bar_path = os.path.join(export_dir, f"Mining_Comparison_{timestamp}.png")
            self.bar_fig.savefig(bar_path, dpi=300, bbox_inches='tight',
                               facecolor='#2b2b2b', edgecolor='none')

            dist_path = os.path.join(export_dir, f"Mining_Distribution_{timestamp}.png")
            self.dist_fig.savefig(dist_path, dpi=300, bbox_inches='tight',
                                  facecolor='#2b2b2b', edgecolor='none')

            from app_utils import centered_message
            centered_message(None, "Export Complete",
                             f"Charts exported successfully!\n\n"
                             f"Timeline: {os.path.basename(timeline_path)}\n"
                             f"Comparison: {os.path.basename(bar_path)}\n"
                             f"{t('graphs.yield_distribution')}: {os.path.basename(dist_path)}\n\n"
                             f"Location: {export_dir}")
            
        except Exception as e:
            messagebox.showerror("Export Error", f"Failed to export charts:\n{str(e)}")
    
    def export_data_csv(self):
        """CSV export deprecated: data CSV export disabled for Mining Analytics."""
        try:
            messagebox.showinfo("Export Disabled", "CSV data export has been removed from Mining Analytics.")
        except Exception:
            print("CSV data export attempted but is disabled.")
    
    def export_all(self):
        """Export both charts and data"""
        try:
            # Ask user for directory
            export_dir = filedialog.askdirectory(
                title="Select folder to save all exports",
                initialdir=os.path.expanduser("~/Desktop")
            )
            
            if not export_dir:
                return
            if self._charts_dirty:
                self.refresh_charts()
            
            # Generate timestamp for unique filenames
            timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            
            # Export charts only (data CSV export disabled)
            timeline_chart_path = os.path.join(export_dir, f"Mining_Timeline_{timestamp}.png")
            self.timeline_fig.savefig(timeline_chart_path, dpi=300, bbox_inches='tight', 
                                    facecolor='#2b2b2b', edgecolor='none')
            
            bar_chart_path = os.path.join(export_dir, f"Mining_Comparison_{timestamp}.png")
            self.bar_fig.savefig(bar_chart_path, dpi=300, bbox_inches='tight', 
                               facecolor='#2b2b2b', edgecolor='none')
            
            from app_utils import centered_message
            centered_message(None, "Export Complete",
                             f"Charts exported successfully!\n\n"
                             f"Charts: {os.path.basename(timeline_chart_path)}, {os.path.basename(bar_chart_path)}\n\n"
                             f"Location: {export_dir}\n\nNote: CSV data export has been disabled.")
            
        except Exception as e:
            messagebox.showerror("Export Error", f"Failed to export all data:\n{str(e)}")
    
    def _export_summary_csv(self, filepath: str):
        """Export mining summary statistics to CSV"""
        summary_data = self.session_analytics.get_live_summary()
        
        with open(filepath, 'w', newline='', encoding='utf-8') as csvfile:
            writer = csv.writer(csvfile)
            
            # Write header
            writer.writerow(['Material', 'Average_Percentage', 'Best_Percentage', 
                           'Latest_Percentage', 'Find_Count', 'Total_Asteroids'])
            
            # Write session summary
            total_asteroids = self.session_analytics.get_total_asteroids()
            
            # Write material data
            for material_name, stats in summary_data.items():
                writer.writerow([
                    material_name,
                    f"{stats['avg_percentage'] or 0.0:.2f}",
                    f"{stats['best_percentage'] or 0.0:.2f}",
                    f"{stats['latest_percentage'] or 0.0:.2f}",
                    stats['find_count'],
                    total_asteroids
                ])
    
    def _export_timeline_csv(self, filepath: str):
        """Export detailed timeline data to CSV"""
        with open(filepath, 'w', newline='', encoding='utf-8') as csvfile:
            writer = csv.writer(csvfile)
            
            # Write header
            writer.writerow(['Timestamp', 'Material', 'Percentage', 'Session_Time_Minutes'])
            
            # Get session start time
            session_start = None
            for material_name, material_stats in self.session_analytics.material_stats.items():
                for find in material_stats.finds:
                    if session_start is None or find.timestamp < session_start:
                        session_start = find.timestamp
            
            if session_start is None:
                return  # No data to export
            
            # Collect all finds and sort by timestamp
            all_finds = []
            for material_name, material_stats in self.session_analytics.material_stats.items():
                for find in material_stats.finds:
                    session_minutes = (find.timestamp - session_start).total_seconds() / 60
                    all_finds.append({
                        'timestamp': find.timestamp,
                        'material': material_name,
                        'percentage': find.percentage,
                        'session_minutes': session_minutes
                    })
            
            # Sort by timestamp
            all_finds.sort(key=lambda x: x['timestamp'])
            
            # Write data
            for find in all_finds:
                writer.writerow([
                    find['timestamp'].strftime('%Y-%m-%d %H:%M:%S'),
                    find['material'],
                    f"{find['percentage']:.2f}",
                    f"{find['session_minutes']:.1f}"
                ])

    def setup_tooltips(self):
        """Setup tooltips for buttons after ToolTip class is assigned"""
        if not hasattr(self, 'ToolTip') or not self.ToolTip:
            return
            
        try:
            # Export button tooltips
            if hasattr(self, 'export_charts_btn') and self.export_charts_btn:
                self.ToolTip(self.export_charts_btn, t('tooltips.chart_export_png'))
            if hasattr(self, 'export_all_btn') and self.export_all_btn:
                self.ToolTip(self.export_all_btn, t('tooltips.chart_export_all'))
        except Exception as e:
            print(f"Warning: Could not setup tooltips for charts: {e}")

# Test function for standalone testing
def test_charts():
    """Test the charts with mock data"""
    
    root = tk.Tk()
    root.title("Mining Analytics Charts Test")
    root.geometry("1000x600")
    root.configure(bg='#2b2b2b')
    
    # Create mock session analytics with test data
    analytics = SessionAnalytics()
    analytics.start_session()
    
    # Add some test data
    import random
    from datetime import datetime, timedelta
    
    materials = ['Platinum', 'Painite', 'Gold', 'Osmium']
    base_time = datetime.now() - timedelta(minutes=30)
    
    for i in range(20):
        for material in materials:
            if random.random() < 0.7:  # 70% chance each material appears
                percentage = random.uniform(15, 45)
                timestamp = base_time + timedelta(minutes=i*1.5)
                
                if material not in analytics.material_stats:
                    from mining_statistics import MaterialStatistics
                    analytics.material_stats[material] = MaterialStatistics(material)
                
                analytics.material_stats[material].add_find(percentage, timestamp)
        
        analytics.total_asteroids_prospected = i + 1
    
    # Create charts panel
    charts = MiningChartsPanel(root, analytics)
    charts.pack(fill="both", expand=True, padx=10, pady=10)
    
    print("🎮 Charts test started!")
    print("📊 Mock data: 20 asteroids with 4 materials")
    print("📈 Check the Timeline and Comparison tabs")
    
    root.mainloop()

if __name__ == "__main__":
    # Only run test function when not in PyInstaller
    import sys
    if not getattr(sys, 'frozen', False):
        test_charts()
