/**
 * ExportChartButton — dropdown button to export a chart container as PNG, SVG, or PDF.
 *
 * Req 13.10 (export comparison charts as PNG), 30.3 (PNG), 30.4 (SVG), 30.5 (PDF).
 *
 * Uses html2canvas for rasterization, native SVG serialization, and jsPDF for PDF.
 */

import { useState, useCallback } from 'react';
import {
  Button,
  Menu,
  MenuItem,
  ListItemIcon,
  ListItemText,
} from '@mui/material';
import DownloadIcon from '@mui/icons-material/Download';
import ImageIcon from '@mui/icons-material/Image';
import DescriptionIcon from '@mui/icons-material/Description';
import CodeIcon from '@mui/icons-material/Code';

export interface ExportChartButtonProps {
  /** Function returning the DOM element wrapping the chart. */
  chartRef: () => HTMLElement | null;
  /** Base filename (without extension). */
  filename?: string;
}

/** Trigger a browser download for a Blob. */
function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

/** Export the chart container as a high-resolution PNG. */
async function exportPng(el: HTMLElement, filename: string) {
  const html2canvas = (await import('html2canvas')).default;
  const canvas = await html2canvas(el, { scale: 2, backgroundColor: '#ffffff' });
  canvas.toBlob((blob) => {
    if (blob) downloadBlob(blob, `${filename}.png`);
  }, 'image/png');
}

/** Export the chart's embedded SVG element. */
function exportSvg(el: HTMLElement, filename: string) {
  const svgEl = el.querySelector('svg');
  if (!svgEl) return;

  // Clone and add white background + xmlns
  const clone = svgEl.cloneNode(true) as SVGSVGElement;
  clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg');

  // Ensure white background
  const bg = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
  bg.setAttribute('width', '100%');
  bg.setAttribute('height', '100%');
  bg.setAttribute('fill', '#ffffff');
  clone.insertBefore(bg, clone.firstChild);

  const serializer = new XMLSerializer();
  const svgString = serializer.serializeToString(clone);
  const blob = new Blob([svgString], { type: 'image/svg+xml;charset=utf-8' });
  downloadBlob(blob, `${filename}.svg`);
}

/** Export the chart container as a PDF page. */
async function exportPdf(el: HTMLElement, filename: string) {
  const html2canvas = (await import('html2canvas')).default;
  const { jsPDF } = await import('jspdf');

  const canvas = await html2canvas(el, { scale: 2, backgroundColor: '#ffffff' });
  const imgData = canvas.toDataURL('image/png');

  const imgWidth = canvas.width;
  const imgHeight = canvas.height;

  // Landscape A4 dimensions in points
  const pdfWidth = 842;
  const pdfHeight = 595;
  const margin = 20;

  const contentWidth = pdfWidth - margin * 2;
  const contentHeight = (imgHeight / imgWidth) * contentWidth;

  const orientation = contentHeight > pdfHeight - margin * 2 ? 'portrait' : 'landscape';
  const pdf = new jsPDF({ orientation, unit: 'pt', format: 'a4' });

  const finalWidth = orientation === 'portrait' ? 595 - margin * 2 : contentWidth;
  const finalHeight = (imgHeight / imgWidth) * finalWidth;

  pdf.addImage(imgData, 'PNG', margin, margin, finalWidth, finalHeight);
  pdf.save(`${filename}.pdf`);
}

export function ExportChartButton({ chartRef, filename = 'chart' }: ExportChartButtonProps) {
  const [anchorEl, setAnchorEl] = useState<HTMLElement | null>(null);
  const open = Boolean(anchorEl);

  const handleClick = useCallback((e: React.MouseEvent<HTMLButtonElement>) => {
    setAnchorEl(e.currentTarget);
  }, []);

  const handleClose = useCallback(() => {
    setAnchorEl(null);
  }, []);

  const handleExport = useCallback(
    async (format: 'png' | 'svg' | 'pdf') => {
      handleClose();
      const el = chartRef();
      if (!el) return;

      switch (format) {
        case 'png':
          await exportPng(el, filename);
          break;
        case 'svg':
          exportSvg(el, filename);
          break;
        case 'pdf':
          await exportPdf(el, filename);
          break;
      }
    },
    [chartRef, filename, handleClose],
  );

  return (
    <>
      <Button
        size="small"
        variant="outlined"
        startIcon={<DownloadIcon />}
        onClick={handleClick}
        aria-label="Export chart"
      >
        Export Chart
      </Button>
      <Menu anchorEl={anchorEl} open={open} onClose={handleClose}>
        <MenuItem onClick={() => handleExport('png')}>
          <ListItemIcon>
            <ImageIcon fontSize="small" />
          </ListItemIcon>
          <ListItemText>PNG Image</ListItemText>
        </MenuItem>
        <MenuItem onClick={() => handleExport('svg')}>
          <ListItemIcon>
            <CodeIcon fontSize="small" />
          </ListItemIcon>
          <ListItemText>SVG Vector</ListItemText>
        </MenuItem>
        <MenuItem onClick={() => handleExport('pdf')}>
          <ListItemIcon>
            <DescriptionIcon fontSize="small" />
          </ListItemIcon>
          <ListItemText>PDF Document</ListItemText>
        </MenuItem>
      </Menu>
    </>
  );
}
