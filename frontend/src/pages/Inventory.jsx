import { useState, useEffect, useRef, useMemo, useCallback } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogFooter, DialogDescription } from "@/components/ui/dialog";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Checkbox } from "@/components/ui/checkbox";
import { itemApi } from "@/lib/api";
import { Package, Plus, Search, Loader2, Upload, Download, Barcode, Copy, Check, AlertCircle, AlertTriangle, Edit2, Trash2, Printer, Tag, Zap, TrendingUp, TrendingDown, DollarSign, ArrowUpDown, BarChart3, FileSpreadsheet, CheckCircle, XCircle, ArrowRight, Settings2, GripVertical, Eye, EyeOff, RotateCcw, Calendar, Target, Activity, Radio, X } from "lucide-react";
import { toast } from "sonner";
import axios from "axios";
import JsBarcode from 'jsbarcode';
import { Progress } from "@/components/ui/progress";
import * as XLSX from "xlsx";
import PlanLimitModal from "@/components/PlanLimitModal";
import { DndContext, closestCenter, KeyboardSensor, PointerSensor, useSensor, useSensors } from '@dnd-kit/core';
import { arrayMove, SortableContext, sortableKeyboardCoordinates, horizontalListSortingStrategy, useSortable } from '@dnd-kit/sortable';
import { CSS } from '@dnd-kit/utilities';
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer, ReferenceLine, Area, AreaChart } from 'recharts';
import { useScannerListener } from "@/hooks/useScannerListener";

const API = `${process.env.REACT_APP_BACKEND_URL}/api`;

const STATUS_OPTIONS = [
  { value: "all", label: "Todos" },
  { value: "available", label: "Disponible" },
  { value: "rented", label: "Alquilado" },
  { value: "maintenance", label: "Mantenimiento" },
  { value: "retired", label: "Baja" },
];

const CATEGORY_OPTIONS = [
  { value: "all", label: "Todas" },
  { value: "MEDIA", label: "Media" },
  { value: "ALTA", label: "Alta" },
  { value: "SUPERIOR", label: "Superior" },
];

// Column definitions for customizable table
const ALL_COLUMNS = [
  { id: "internal_code", label: "Código/Nombre", width: "w-32", required: true },
  { id: "barcode", label: "Cód. Barras", width: "w-28" },
  { id: "barcode_2", label: "C. Barras 2", width: "w-28" },
  { id: "serial_number", label: "Nº Serie", width: "w-28" },
  { id: "item_type", label: "Tipo", width: "w-24" },
  { id: "brand_model", label: "Marca / Modelo", width: "w-40" },
  { id: "size", label: "Talla", width: "w-16" },
  { id: "binding", label: "Fijación", width: "w-28" },
  { id: "status", label: "Estado", width: "w-24" },
  { id: "stock", label: "Stock", width: "w-24" },
  { id: "location", label: "Ubicación", width: "w-24" },
  { id: "days_used", label: "Días Uso", width: "w-20" },
  { id: "maintenance", label: "Mantenimiento", width: "w-28" },
  { id: "purchase_price", label: "Coste", width: "w-20" },
  { id: "rental_price", label: "Precio Alq.", width: "w-20" },
  { id: "purchase_date", label: "F. Compra", width: "w-24" },
];

const DEFAULT_VISIBLE_COLUMNS = ["internal_code", "barcode", "barcode_2", "item_type", "brand_model", "size", "status", "stock", "days_used", "maintenance"];
const DEFAULT_COLUMN_ORDER = ALL_COLUMNS.map(c => c.id);

// Sortable Header Component
function SortableHeader({ id, children, width }) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({ id });
  
  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
    opacity: isDragging ? 0.5 : 1,
    cursor: 'grab',
  };
  
  return (
    <TableHead 
      ref={setNodeRef} 
      style={style} 
      className={`${width} select-none`}
      {...attributes}
    >
      <div className="flex items-center gap-1" {...listeners}>
        <GripVertical className="h-3 w-3 text-slate-400 opacity-50" />
        {children}
      </div>
    </TableHead>
  );
}

export default function Inventory() {
  const [items, setItems] = useState([]);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [page, setPage] = useState(1);
  const [hasMore, setHasMore] = useState(true);
  const [totalItems, setTotalItems] = useState(0);
  const observerTarget = useRef(null);
  
  const [searchTerm, setSearchTerm] = useState("");
  const [debouncedSearch, setDebouncedSearch] = useState("");
  const [filterStatus, setFilterStatus] = useState("all");
  const [filterType, setFilterType] = useState("all");
  const [showAddDialog, setShowAddDialog] = useState(false);
  const [showImportDialog, setShowImportDialog] = useState(false);
  const [showGenerateDialog, setShowGenerateDialog] = useState(false);
  const [showEditDialog, setShowEditDialog] = useState(false);
  const [showDeleteDialog, setShowDeleteDialog] = useState(false);
  const [showAddTypeDialog, setShowAddTypeDialog] = useState(false);
  const [editingItem, setEditingItem] = useState(null);
  const [deletingItem, setDeletingItem] = useState(null);
  const [importLoading, setImportLoading] = useState(false);
  const [planLimitModal, setPlanLimitModal] = useState({ open: false, limitType: '', currentCount: 0, maxCount: 0, planType: '' });
  const [importResult, setImportResult] = useState(null);
  const [generatedBarcodes, setGeneratedBarcodes] = useState([]);
  const [barcodePrefix, setBarcodePrefix] = useState("SKI");
  const [barcodeCount, setBarcodeCount] = useState(5);
  const [itemTypes, setItemTypes] = useState([]);
  const [tariffs, setTariffs] = useState([]); // Store all tariffs for price lookup
  const [newTypeName, setNewTypeName] = useState("");
  const [showProfitability, setShowProfitability] = useState(false);
  const [profitabilitySummary, setProfitabilitySummary] = useState(null);
  const [sortBy, setSortBy] = useState("");
  
  // Date range filter for profitability
  const [profitabilityDateRange, setProfitabilityDateRange] = useState({
    start: "",
    end: ""
  });
  
  const fileInputRef = useRef(null);
  const importFileRef = useRef(null);
  
  // MULTI-SELECT for bulk delete
  const [selectedItems, setSelectedItems] = useState(new Set());
  const [showBulkDeleteDialog, setShowBulkDeleteDialog] = useState(false);
  const [bulkDeleting, setBulkDeleting] = useState(false);
  
  // Filtered items (currently server-side, but we use items directly)
  const filteredItems = items;
  
  // Column customization states
  const [columnOrder, setColumnOrder] = useState(() => {
    const saved = localStorage.getItem('inventory_column_order');
    return saved ? JSON.parse(saved) : DEFAULT_COLUMN_ORDER;
  });
  
  // ========== DEBOUNCE SEARCH ==========
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearch(searchTerm);
    }, 300);
    return () => clearTimeout(timer);
  }, [searchTerm]);

  const [visibleColumns, setVisibleColumns] = useState(() => {
    const saved = localStorage.getItem('inventory_visible_columns');
    return saved ? JSON.parse(saved) : DEFAULT_VISIBLE_COLUMNS;
  });
  const [showColumnConfig, setShowColumnConfig] = useState(false);
  
  // Delete type confirmation modal
  const [deleteTypeData, setDeleteTypeData] = useState(null); // { typeId, typeName }
  
  // Individual Item Profitability Modal
  const [selectedItemForProfit, setSelectedItemForProfit] = useState(null);
  const [showProfitModal, setShowProfitModal] = useState(false);
  const [loadingProfit, setLoadingProfit] = useState(false);
  const [itemProfitData, setItemProfitData] = useState(null);
  
  // SCANNER QUICK-ENTRY MODE STATES
  const [scannerMode, setScannerMode] = useState(false); // Toggle for auto-save mode
  const [scannerSaving, setScannerSaving] = useState(false); // Loading state during auto-save
  const [scannerFeedback, setScannerFeedback] = useState(null); // 'success' | 'duplicate' | 'error' | null
  const [savedCount, setSavedCount] = useState(0); // Count of items saved in current session
  const barcodeInputRef = useRef(null);
  const barcode2InputRef = useRef(null);
  const internalCodeInputRef = useRef(null);
  const mainSearchRef = useRef(null); // Ref for main search input (global scanner target)
  
  // GLOBAL SCANNER LISTENER - Captures HID barcode scanner input
  const handleGlobalScan = useCallback(async (scannedCode) => {
    console.log('[SCANNER] Global scan detected:', scannedCode);
    
    // If add dialog is open and scanner mode is active, handle differently
    if (showAddDialog && scannerMode) {
      // The dialog's own handler will manage this
      return;
    }
    
    // Search for the scanned code in inventory
    setSearchTerm(scannedCode);
    
    // Check if item exists
    try {
      const existingItem = await checkBarcodeExists(scannedCode);
      if (existingItem) {
        // Open edit dialog for existing item
        toast.info(`Artículo encontrado: ${existingItem.internal_code || scannedCode}`, { duration: 2000 });
        setEditingItem({
          ...existingItem,
          serial_number: existingItem.serial_number || "",
          binding: existingItem.binding || "",
          purchase_price: (existingItem.purchase_price || 0).toString(),
          maintenance_interval: (existingItem.maintenance_interval || 30).toString()
        });
        setShowEditDialog(true);
      } else {
        // Item not found - offer to create
        toast.info(`Código "${scannedCode}" no encontrado. ¿Crear nuevo artículo?`, {
          duration: 4000,
          action: {
            label: "Crear",
            onClick: () => {
              setNewItem(prev => ({
                ...prev,
                barcode: scannedCode,
                internal_code: scannedCode.toUpperCase()
              }));
              setShowAddDialog(true);
            }
          }
        });
      }
    } catch (error) {
      console.error('[SCANNER] Error processing scan:', error);
    }
    
    // Trigger search
    loadItems(true);
  }, [showAddDialog, scannerMode]);
  
  const { isScanning: globalScannerActive, forceFocus: focusMainSearch } = useScannerListener({
    onScan: handleGlobalScan,
    inputRef: mainSearchRef,
    enabled: !showAddDialog && !showEditDialog, // Disable when dialogs are open
    minLength: 3,
    maxTimeBetweenKeys: 50,
    scannerDetectionThreshold: 4,
    autoFocus: false, // Don't auto-focus main search, only capture
  });
  
  // DnD sensors
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates })
  );
  
  // Save column preferences to localStorage
  useEffect(() => {
    localStorage.setItem('inventory_column_order', JSON.stringify(columnOrder));
  }, [columnOrder]);
  
  useEffect(() => {
    localStorage.setItem('inventory_visible_columns', JSON.stringify(visibleColumns));
  }, [visibleColumns]);

  // Get ordered and visible columns
  const orderedVisibleColumns = useMemo(() => {
    return columnOrder
      .filter(id => visibleColumns.includes(id))
      .map(id => ALL_COLUMNS.find(c => c.id === id))
      .filter(Boolean);
  }, [columnOrder, visibleColumns]);

  // Handle drag end
  const handleDragEnd = (event) => {
    const { active, over } = event;
    if (active.id !== over?.id) {
      setColumnOrder((items) => {
        const oldIndex = items.indexOf(active.id);
        const newIndex = items.indexOf(over.id);
        return arrayMove(items, oldIndex, newIndex);
      });
      toast.success("Orden de columnas guardado");
    }
  };

  // Toggle column visibility
  const toggleColumnVisibility = (columnId) => {
    const column = ALL_COLUMNS.find(c => c.id === columnId);
    if (column?.required) return; // Can't hide required columns
    
    setVisibleColumns(prev => {
      if (prev.includes(columnId)) {
        return prev.filter(id => id !== columnId);
      } else {
        return [...prev, columnId];
      }
    });
  };

  // Reset column configuration
  const resetColumnConfig = () => {
    setColumnOrder(DEFAULT_COLUMN_ORDER);
    setVisibleColumns(DEFAULT_VISIBLE_COLUMNS);
    toast.success("Configuración de columnas restaurada");
  };
  
  // Import states for new universal importer
  const [importStep, setImportStep] = useState(1);
  const [importFile, setImportFile] = useState(null);
  const [importData, setImportData] = useState([]);
  const [fileColumns, setFileColumns] = useState([]);
  const [columnMapping, setColumnMapping] = useState({});

  // System fields for inventory mapping
  const inventoryFields = [
    { value: "internal_code", label: "Código Interno *", required: true },
    { value: "barcode", label: "Código de Barras", required: false },
    { value: "serial_number", label: "Número de Serie", required: false },
    { value: "item_type", label: "Tipo de Artículo *", required: true },
    { value: "brand", label: "Marca *", required: true },
    { value: "model", label: "Modelo", required: false },
    { value: "size", label: "Talla *", required: true },
    { value: "binding", label: "Fijación", required: false },
    { value: "purchase_price", label: "Precio de Compra", required: false },
    { value: "purchase_date", label: "Fecha de Compra", required: false },
    { value: "location", label: "Ubicación", required: false }
  ];
  
  const [newItem, setNewItem] = useState({
    internal_code: "",
    barcode: "",
    barcode_2: "",  // Secondary barcode
    serial_number: "",
    item_type: "",  // Empty by default - user selects from custom types
    brand: "",
    model: "",
    size: "",
    binding: "",
    purchase_price: "",
    acquisition_cost: "",
    purchase_date: new Date().toISOString().split('T')[0],
    location: "",
    maintenance_interval: "30",
    category: "STANDARD",  // Default category for all items (hidden from user)
    // Generic item fields
    is_generic: false,
    name: "",
    stock_total: "",
    rental_price: ""
  });

  useEffect(() => {
    syncAndLoadItemTypes();
    loadTariffs();
  }, []);

  const syncAndLoadItemTypes = async () => {
    try {
      // 🔄 SELF-HEALING: Sincronizar tipos del inventario primero
      await axios.post(`${API}/item-types/sync`, {}, {
        headers: { 'Authorization': `Bearer ${localStorage.getItem('token')}` }
      });
      
      // Luego cargar los tipos actualizados
      await loadItemTypes();
    } catch (error) {
      console.error("Error syncing item types:", error);
      // Si falla la sync, intentar cargar tipos de todos modos
      loadItemTypes();
    }
  };

  const loadItemTypes = async () => {
    try {
      const response = await axios.get(`${API}/item-types`, {
        headers: { 'Authorization': `Bearer ${localStorage.getItem('token')}` }
      });
      setItemTypes(response.data);
    } catch (error) {
      console.error("Error loading item types:", error);
      // No fallback - empty list if API fails (user creates their own types)
      setItemTypes([]);
    }
  };

  const loadTariffs = async () => {
    try {
      const response = await axios.get(`${API}/tariffs`, {
        headers: { 'Authorization': `Bearer ${localStorage.getItem('token')}` }
      });
      setTariffs(response.data);
    } catch (error) {
      console.error("Error loading tariffs:", error);
      setTariffs([]);
    }
  };

  const loadItems = async (reset = false) => {
    const currentPage = reset ? 1 : page;
    
    if (reset) {
      setLoading(true);
    } else {
      setLoadingMore(true);
    }

    try {
      const params = new URLSearchParams({
        page: currentPage.toString(),
        limit: '500',
      });
      
      if (filterStatus && filterStatus !== "all") {
        params.append('status', filterStatus);
      }
      if (filterType && filterType !== "all") {
        params.append('item_type', filterType);
      }
      if (debouncedSearch) {
        params.append('search', debouncedSearch);
      }
      
      // Use profitability endpoint if enabled
      if (showProfitability) {
        // For now, fallback to old endpoint for profitability view
        // TODO: Optimize profitability endpoint with pagination
        const response = await axios.get(`${API}/items/with-profitability`, {
          params: {
            status: filterStatus !== "all" ? filterStatus : undefined,
            item_type: filterType !== "all" ? filterType : undefined,
            search: debouncedSearch || undefined,
            sort_by: sortBy || undefined,
            start_date: profitabilityDateRange.start || undefined,
            end_date: profitabilityDateRange.end || undefined
          },
          headers: { 'Authorization': `Bearer ${localStorage.getItem('token')}` }
        });
        setItems(response.data.items);
        setProfitabilitySummary(response.data.summary);
        setHasMore(false); // Disable scroll for profitability view
        setTotalItems(response.data.items.length);
      } else {
        const response = await axios.get(`${API}/items/paginated/list?${params}`, {
          headers: { 'Authorization': `Bearer ${localStorage.getItem('token')}` }
        });

        const newItems = response.data.items;
        const pagination = response.data.pagination;

        if (reset) {
          setItems(newItems);
          setPage(1);
        } else {
          setItems(prev => [...prev, ...newItems]);
        }

        setHasMore(pagination.has_next);
        setTotalItems(pagination.total);
        
        if (!reset) {
          setPage(currentPage + 1);
        }
      }
    } catch (error) {
      console.error("Error loading items:", error);
      toast.error("Error al cargar inventario");
    } finally {
      setLoading(false);
      setLoadingMore(false);
    }
  };

  useEffect(() => {
    setItems([]);
    setPage(1);
    setHasMore(true);
    loadItems(true);
  }, [filterStatus, filterType, debouncedSearch, showProfitability, sortBy, profitabilityDateRange]);

  // ========== INFINITE SCROLL OBSERVER ==========
  useEffect(() => {
    if (showProfitability) return; // Disable for profitability view
    
    const observer = new IntersectionObserver(
      entries => {
        if (entries[0].isIntersecting && hasMore && !loading && !loadingMore) {
          loadItems(false);
        }
      },
      { threshold: 0.1 }
    );

    if (observerTarget.current) {
      observer.observe(observerTarget.current);
    }

    return () => {
      if (observerTarget.current) {
        observer.unobserve(observerTarget.current);
      }
    };
  }, [hasMore, loading, loadingMore, page, debouncedSearch, filterStatus, filterType, showProfitability]);

  // Load individual item profitability data
  const loadItemProfitability = async (item) => {
    setSelectedItemForProfit(item);
    setShowProfitModal(true);
    setLoadingProfit(true);
    setItemProfitData(null);
    
    try {
      // Get profitability data for this specific item
      const response = await axios.get(`${API}/items/${item.id}/profitability`, {
        headers: { 'Authorization': `Bearer ${localStorage.getItem('token')}` }
      });
      setItemProfitData(response.data);
    } catch (error) {
      console.error('Error loading profitability:', error);
      // If endpoint doesn't exist, calculate from item data
      const purchasePrice = item.purchase_price || item.acquisition_cost || 0;
      const revenue = item.total_revenue || 0;
      const profit = revenue - purchasePrice;
      const amortizationPercent = purchasePrice > 0 ? Math.min(100, (revenue / purchasePrice) * 100) : (revenue > 0 ? 100 : 0);
      
      setItemProfitData({
        item_id: item.id,
        purchase_price: purchasePrice,
        total_revenue: revenue,
        net_profit: profit,
        amortization_percent: amortizationPercent,
        rental_count: item.rental_count || 0,
        is_amortized: amortizationPercent >= 100
      });
    } finally {
      setLoadingProfit(false);
    }
  };

  const handleSearch = (e) => {
    e.preventDefault();
    loadItems(true);
  };

  const createItem = async () => {
    // Validation depends on item type
    if (newItem.is_generic) {
      // Generic item validation
      const stockNum = parseInt(newItem.stock_total);
      if (!newItem.name?.trim()) {
        toast.error("El nombre es obligatorio");
        return;
      }
      if (!newItem.item_type) {
        toast.error("Selecciona un tipo de artículo");
        return;
      }
      if (!newItem.stock_total || isNaN(stockNum) || stockNum < 1) {
        toast.error("El stock debe ser al menos 1 unidad");
        return;
      }
    } else {
      // Regular item validation
      if (!newItem.internal_code?.trim()) {
        toast.error("El código interno es obligatorio");
        return;
      }
      if (!newItem.item_type) {
        toast.error("Selecciona un tipo de artículo");
        return;
      }
    }
    
    try {
      // Clean numeric fields - convert empty strings to proper defaults
      const cleanNumber = (val, defaultVal = 0) => {
        const num = parseFloat(val);
        return isNaN(num) ? defaultVal : num;
      };
      const cleanInt = (val, defaultVal = 0) => {
        const num = parseInt(val);
        return isNaN(num) ? defaultVal : num;
      };

      const itemToCreate = {
        item_type: newItem.item_type,
        is_generic: newItem.is_generic || false,
        name: newItem.name?.trim() || "",
        barcode: newItem.is_generic ? "" : (newItem.barcode || `BC-${newItem.internal_code}`),
        barcode_2: newItem.is_generic ? "" : (newItem.barcode_2 || ""),
        internal_code: newItem.internal_code || "",
        serial_number: newItem.serial_number || "",
        brand: newItem.brand || "",
        model: newItem.model || "",
        size: newItem.size || "",
        binding: newItem.binding || "",
        location: newItem.location || "",
        category: "STANDARD",  // Always STANDARD for individual items
        purchase_price: cleanNumber(newItem.purchase_price, 0),
        purchase_date: newItem.purchase_date || "",
        maintenance_interval: cleanInt(newItem.maintenance_interval, 30),
        stock_total: cleanInt(newItem.stock_total, 0),
        rental_price: cleanNumber(newItem.rental_price, 0)
      };
      
      await itemApi.create(itemToCreate);
      toast.success(newItem.is_generic ? "Artículo genérico creado correctamente" : "Artículo creado correctamente");
      setShowAddDialog(false);
      resetNewItem();
      loadItems(true);
    } catch (error) {
      // Handle plan limit exceeded
      const detail = error.response?.data?.detail;
      if (error.response?.status === 403 && typeof detail === 'object' && detail?.error === 'PLAN_LIMIT_EXCEEDED') {
        setPlanLimitModal({
          open: true,
          limitType: detail.limit_type,
          currentCount: detail.current_count,
          maxCount: detail.max_allowed,
          planType: detail.plan_type || detail.plan_name
        });
        return;
      }
      // Handle Pydantic validation errors (array of objects) or string errors
      let errorMsg = "Error al crear artículo";
      if (typeof detail === 'string') {
        errorMsg = detail;
      } else if (Array.isArray(detail) && detail.length > 0) {
        errorMsg = detail.map(e => e.msg || e.message || JSON.stringify(e)).join(', ');
      }
      toast.error(errorMsg);
    }
  };

  const resetNewItem = () => {
    setNewItem({
      internal_code: "",
      barcode: "",
      barcode_2: "",
      serial_number: "",
      item_type: "",
      brand: "",
      model: "",
      size: "",
      binding: "",
      purchase_price: "",
      purchase_date: new Date().toISOString().split('T')[0],
      location: "",
      maintenance_interval: "30",
      category: "STANDARD",
      is_generic: false,
      name: "",
      stock_total: "",
      rental_price: ""
    });
  };

  // ============== SCANNER QUICK-ENTRY FUNCTIONS ==============
  
  // Check if barcode/code exists and return item if found
  const checkBarcodeExists = async (code) => {
    if (!code || code.trim() === "") return null;
    try {
      const response = await axios.get(`${API}/items/check-barcode/${encodeURIComponent(code.trim())}`, {
        headers: { 'Authorization': `Bearer ${localStorage.getItem('token')}` }
      });
      if (response.data.exists && response.data.item) {
        return response.data.item;
      }
      return null;
    } catch (error) {
      console.error("Error checking barcode:", error);
      return null;
    }
  };

  // Reset form for next scan but preserve certain fields (type, category)
  const resetForNextScan = () => {
    setNewItem(prev => ({
      ...prev,
      internal_code: "",
      barcode: "",
      barcode_2: "",
      serial_number: "",
      brand: "",
      model: "",
      size: "",
      binding: "",
      purchase_price: "",
      location: "",
      name: "",
      stock_total: ""
      // Keep: item_type, category, maintenance_interval, purchase_date, is_generic, rental_price
    }));
  };

  // Show visual feedback for scanner operations
  const showScannerFeedback = (type) => {
    setScannerFeedback(type);
    // Auto-clear feedback after delay
    setTimeout(() => setScannerFeedback(null), 1500);
  };

  // Handle scanner input (Enter key press) for barcode fields
  const handleScannerEnter = async (e, fieldType) => {
    // Only trigger on Enter key
    if (e.key !== 'Enter') return;
    e.preventDefault();
    
    // If not in scanner mode, don't auto-save
    if (!scannerMode) return;
    
    const scannedCode = e.target.value.trim();
    if (!scannedCode) return;
    
    setScannerSaving(true);
    
    try {
      // First check if code already exists
      const existingItem = await checkBarcodeExists(scannedCode);
      
      if (existingItem) {
        // CODE EXISTS - Open edit dialog for existing item
        showScannerFeedback('duplicate');
        toast.info(`Código "${scannedCode}" ya existe. Abriendo ficha...`, { duration: 2000 });
        
        // Close add dialog and open edit dialog with existing item
        setShowAddDialog(false);
        setEditingItem({
          ...existingItem,
          serial_number: existingItem.serial_number || "",
          binding: existingItem.binding || "",
          purchase_price: (existingItem.purchase_price || 0).toString(),
          maintenance_interval: (existingItem.maintenance_interval || 30).toString()
        });
        setShowEditDialog(true);
        setScannerSaving(false);
        return;
      }
      
      // CODE DOESN'T EXIST - Set it in the appropriate field and try to save
      let itemToSave = { ...newItem };
      
      if (fieldType === 'barcode') {
        itemToSave.barcode = scannedCode;
        // If internal_code is empty, use barcode as internal_code
        if (!itemToSave.internal_code) {
          itemToSave.internal_code = scannedCode.toUpperCase();
        }
      } else if (fieldType === 'barcode_2') {
        itemToSave.barcode_2 = scannedCode;
      } else if (fieldType === 'internal_code') {
        itemToSave.internal_code = scannedCode.toUpperCase();
        // If barcode is empty, use internal_code as barcode
        if (!itemToSave.barcode) {
          itemToSave.barcode = scannedCode;
        }
      }
      
      // Update state for visual feedback
      setNewItem(itemToSave);
      
      // Validate minimum required fields
      if (!itemToSave.item_type) {
        toast.error("Selecciona un tipo de artículo antes de escanear", { duration: 3000 });
        setScannerSaving(false);
        return;
      }
      
      // Try to save the item
      await createItemQuick(itemToSave);
      
    } catch (error) {
      console.error("Scanner error:", error);
      showScannerFeedback('error');
      toast.error("Error al procesar el código escaneado");
    } finally {
      setScannerSaving(false);
    }
  };

  // Quick create item for scanner mode (simplified version of createItem)
  const createItemQuick = async (itemData) => {
    try {
      // Clean numeric fields
      const cleanNumber = (val, defaultVal = 0) => {
        const num = parseFloat(val);
        return isNaN(num) ? defaultVal : num;
      };
      const cleanInt = (val, defaultVal = 0) => {
        const num = parseInt(val);
        return isNaN(num) ? defaultVal : num;
      };

      const itemToCreate = {
        item_type: itemData.item_type,
        is_generic: itemData.is_generic || false,
        name: itemData.name?.trim() || "",
        barcode: itemData.is_generic ? "" : (itemData.barcode || `BC-${itemData.internal_code}`),
        barcode_2: itemData.is_generic ? "" : (itemData.barcode_2 || ""),
        internal_code: itemData.internal_code || "",
        serial_number: itemData.serial_number || "",
        brand: itemData.brand || "",
        model: itemData.model || "",
        size: itemData.size || "",
        binding: itemData.binding || "",
        location: itemData.location || "",
        category: "STANDARD",  // Always STANDARD for individual items
        purchase_price: cleanNumber(itemData.purchase_price, 0),
        purchase_date: itemData.purchase_date || "",
        maintenance_interval: cleanInt(itemData.maintenance_interval, 30),
        stock_total: cleanInt(itemData.stock_total, 0),
        rental_price: cleanNumber(itemData.rental_price, 0)
      };
      
      await itemApi.create(itemToCreate);
      
      // SUCCESS!
      showScannerFeedback('success');
      setSavedCount(prev => prev + 1);
      toast.success(`✓ Artículo guardado: ${itemData.internal_code || itemData.barcode}`, { duration: 1500 });
      
      // Reset form for next scan
      resetForNextScan();
      
      // Refocus on barcode field for next scan
      setTimeout(() => {
        if (barcodeInputRef.current) {
          barcodeInputRef.current.focus();
        } else if (internalCodeInputRef.current) {
          internalCodeInputRef.current.focus();
        }
      }, 100);
      
      // Reload items list in background
      loadItems(true);
      
    } catch (error) {
      showScannerFeedback('error');
      const detail = error.response?.data?.detail;
      let errorMsg = "Error al crear artículo";
      if (typeof detail === 'string') {
        errorMsg = detail;
      } else if (Array.isArray(detail) && detail.length > 0) {
        errorMsg = detail.map(e => e.msg || e.message || JSON.stringify(e)).join(', ');
      }
      toast.error(errorMsg);
      throw error;
    }
  };

  // Toggle scanner mode and reset counter
  const toggleScannerMode = () => {
    const newMode = !scannerMode;
    setScannerMode(newMode);
    if (newMode) {
      setSavedCount(0);
      toast.success("🔊 Modo Escáner ACTIVADO - Los artículos se guardarán automáticamente al escanear", { duration: 3000 });
      // Focus on barcode input
      setTimeout(() => {
        if (barcodeInputRef.current) {
          barcodeInputRef.current.focus();
        } else if (internalCodeInputRef.current) {
          internalCodeInputRef.current.focus();
        }
      }, 100);
    } else {
      toast.info(`Modo Escáner desactivado. ${savedCount} artículos guardados.`, { duration: 2000 });
    }
  };

  // ============== END SCANNER FUNCTIONS ==============

  const handleFileUpload = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    
    setImportLoading(true);
    setImportResult(null);
    
    try {
      const formData = new FormData();
      formData.append('file', file);
      
      const response = await axios.post(`${API}/items/import-csv`, formData, {
        headers: { 'Content-Type': 'multipart/form-data' }
      });
      
      setImportResult(response.data);
      if (response.data.created > 0) {
        toast.success(`${response.data.created} artículos importados`);
        loadItems(true);
      }
      if (response.data.errors?.length > 0) {
        toast.warning(`${response.data.errors.length} errores en la importación`);
      }
    } catch (error) {
      toast.error("Error al importar CSV");
      setImportResult({ error: error.response?.data?.detail || "Error desconocido" });
    } finally {
      setImportLoading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  // ============== UNIVERSAL IMPORT FUNCTIONS ==============
  const handleImportFileSelect = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;

    const validExtensions = ['.csv', '.xls', '.xlsx'];
    const fileExt = file.name.substring(file.name.lastIndexOf('.')).toLowerCase();
    
    if (!validExtensions.includes(fileExt)) {
      toast.error("Formato no válido. Usa CSV, XLS o XLSX");
      return;
    }

    setImportFile(file);
    parseImportFile(file);
  };

  const parseImportFile = async (file) => {
    setImportLoading(true);
    try {
      const data = await file.arrayBuffer();
      const workbook = XLSX.read(data, { type: 'array' });
      const sheetName = workbook.SheetNames[0];
      const worksheet = workbook.Sheets[sheetName];
      const jsonData = XLSX.utils.sheet_to_json(worksheet, { header: 1, defval: '' });

      if (jsonData.length < 2) {
        toast.error("El archivo debe tener al menos una fila de cabecera y una de datos");
        setImportLoading(false);
        return;
      }

      const headers = jsonData[0].map((h, idx) => ({
        index: idx,
        name: String(h).trim() || `Columna ${idx + 1}`
      }));

      const rows = jsonData.slice(1).filter(row => row.some(cell => cell !== ''));

      setFileColumns(headers);
      setImportData(rows);
      
      // Auto-map columns
      const autoMapping = {};
      headers.forEach(header => {
        const headerLower = header.name.toLowerCase();
        inventoryFields.forEach(field => {
          const fieldLower = field.label.toLowerCase().replace(' *', '');
          if (
            headerLower === field.value ||
            headerLower.includes(field.value.replace('_', ' ')) ||
            headerLower.includes(field.value.replace('_', '')) ||
            (field.value === 'internal_code' && (headerLower.includes('interno') || headerLower.includes('código') || headerLower.includes('codigo') || headerLower.includes('ref'))) ||
            (field.value === 'barcode' && (headerLower.includes('barras') || headerLower.includes('ean') || headerLower.includes('upc'))) ||
            (field.value === 'item_type' && (headerLower.includes('tipo') || headerLower.includes('categoría') || headerLower.includes('categoria'))) ||
            (field.value === 'brand' && (headerLower.includes('marca') || headerLower.includes('fabricante'))) ||
            (field.value === 'model' && (headerLower.includes('modelo') || headerLower.includes('referencia'))) ||
            (field.value === 'size' && (headerLower.includes('talla') || headerLower.includes('tamaño') || headerLower.includes('medida'))) ||
            (field.value === 'purchase_price' && (headerLower.includes('precio') || headerLower.includes('coste') || headerLower.includes('costo') || headerLower.includes('pvp'))) ||
            (field.value === 'purchase_date' && (headerLower.includes('fecha') || headerLower.includes('compra'))) ||
            (field.value === 'location' && (headerLower.includes('ubicación') || headerLower.includes('ubicacion') || headerLower.includes('almacén') || headerLower.includes('almacen')))
          ) {
            if (!autoMapping[field.value]) {
              autoMapping[field.value] = header.index;
            }
          }
        });
      });

      setColumnMapping(autoMapping);
      setImportStep(2);
    } catch (error) {
      console.error("Error parsing file:", error);
      toast.error("Error al leer el archivo");
    } finally {
      setImportLoading(false);
    }
  };

  const getMappedInventoryPreview = () => {
    return importData.slice(0, 5).map(row => {
      const mapped = {};
      Object.entries(columnMapping).forEach(([field, colIndex]) => {
        if (colIndex !== undefined && colIndex !== null && colIndex !== -1) {
          mapped[field] = row[colIndex] || '';
        }
      });
      return mapped;
    });
  };

  const validateInventoryMapping = () => {
    const requiredFields = inventoryFields.filter(f => f.required).map(f => f.value);
    const missingFields = requiredFields.filter(field => 
      columnMapping[field] === undefined || columnMapping[field] === null || columnMapping[field] === -1
    );

    if (missingFields.length > 0) {
      const missingLabels = missingFields.map(f => 
        inventoryFields.find(sf => sf.value === f)?.label
      ).join(', ');
      toast.error(`Campos obligatorios sin mapear: ${missingLabels}`);
      return false;
    }
    return true;
  };

  const goToInventoryPreview = () => {
    if (validateInventoryMapping()) {
      setImportStep(3);
    }
  };

  const executeInventoryImport = async () => {
    setImportLoading(true);
    try {
      const itemsToImport = importData.map(row => {
        const item = {};
        Object.entries(columnMapping).forEach(([field, colIndex]) => {
          if (colIndex !== undefined && colIndex !== null && colIndex !== -1) {
            let value = row[colIndex] || '';
            // Convert all values to strings first (XLSX may parse numbers)
            value = String(value).trim();
            
            if (field === 'internal_code') {
              value = value.toUpperCase();
            }
            if (field === 'item_type') {
              value = value.toLowerCase();
            }
            if (field === 'purchase_price') {
              value = parseFloat(value.replace(',', '.')) || 0;
            }
            item[field] = value;
          }
        });
        return item;
      }).filter(i => i.internal_code && i.item_type && i.brand && i.size);

      if (itemsToImport.length === 0) {
        toast.error("No hay artículos válidos para importar");
        setImportLoading(false);
        return;
      }

      const response = await axios.post(`${API}/items/import`, {
        items: itemsToImport
      }, {
        headers: { 'Authorization': `Bearer ${localStorage.getItem('token')}` }
      });

      setImportResult(response.data);
      setImportStep(4);
      
      if (response.data.imported > 0) {
        toast.success(`${response.data.imported} artículos importados correctamente`);
        loadItems(true);
      }
    } catch (error) {
      console.error("Import error:", error);
      const detail = error.response?.data?.detail;
      if (error.response?.status === 403 && typeof detail === 'object' && detail?.error === 'PLAN_LIMIT_EXCEEDED') {
        setPlanLimitModal({
          open: true,
          limitType: detail.limit_type,
          currentCount: detail.current_count,
          maxCount: detail.max_allowed,
          planType: detail.plan_type
        });
        return;
      }
      let errorMessage = "Error al importar artículos";
      if (detail) {
        errorMessage = typeof detail === 'string' ? detail : (detail.message || JSON.stringify(detail));
      }
      toast.error(errorMessage);
    } finally {
      setImportLoading(false);
    }
  };

  const resetInventoryImport = () => {
    setImportStep(1);
    setImportFile(null);
    setImportData([]);
    setFileColumns([]);
    setColumnMapping({});
    setImportResult(null);
    if (importFileRef.current) {
      importFileRef.current.value = '';
    }
  };

  const closeImportDialog = () => {
    setShowImportDialog(false);
    resetInventoryImport();
  };

  const exportCSV = async () => {
    try {
      const response = await axios.get(`${API}/items/export-csv`, {
        responseType: 'blob'
      });
      
      const url = window.URL.createObjectURL(new Blob([response.data]));
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', 'inventario.csv');
      document.body.appendChild(link);
      link.click();
      link.remove();
      
      toast.success("Inventario exportado");
    } catch (error) {
      toast.error("Error al exportar");
    }
  };

  const generateBarcodes = async () => {
    try {
      const response = await axios.post(`${API}/items/generate-barcodes`, {
        prefix: barcodePrefix,
        count: barcodeCount
      });
      setGeneratedBarcodes(response.data.barcodes);
      toast.success(`${response.data.barcodes.length} códigos generados`);
    } catch (error) {
      toast.error("Error al generar códigos");
    }
  };

  const copyBarcode = (barcode) => {
    navigator.clipboard.writeText(barcode);
    toast.success("Código copiado");
  };

  const selectGeneratedBarcode = (barcode) => {
    setNewItem({ ...newItem, barcode });
    setShowGenerateDialog(false);
    setShowAddDialog(true);
  };

  const getStatusBadge = (status) => {
    const styles = {
      available: "bg-emerald-600 text-white border-0",
      rented: "bg-red-500 text-white border-0",
      maintenance: "bg-amber-600 text-white border-0",
      retired: "bg-slate-500 text-white border-0"
    };
    const labels = {
      available: "Disponible",
      rented: "Alquilado",
      maintenance: "Mantenimiento",
      retired: "Baja"
    };
    return <Badge className={styles[status]}>{labels[status]}</Badge>;
  };

  const downloadTemplate = () => {
    const template = `barcode,item_type,brand,model,size,purchase_price,purchase_date,location,maintenance_interval
SKI001,ski,Salomon,X-Max,170,350,2024-01-15,Estante A1,30
SKI002,boots,Atomic,Hawx,27.5,200,2024-01-15,Estante B2,50
SKI003,helmet,Giro,Neo,M,80,2024-01-15,Estante C1,100`;
    
    const blob = new Blob([template], { type: 'text/csv' });
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.setAttribute('download', 'plantilla_inventario.csv');
    document.body.appendChild(link);
    link.click();
    link.remove();
    toast.success("Plantilla descargada");
  };

  const openEditDialog = (item) => {
    // Get the current price from tariffs for this item type
    const tariff = tariffs.find(t => t.item_type === item.item_type);
    const suggestedPrice = tariff?.day_1 || tariff?.days_1 || 0;
    
    setEditingItem({
      ...item,
      serial_number: item.serial_number || "",
      binding: item.binding || "",
      purchase_price: (item.purchase_price || 0).toString(),  // Fix: Add default value before toString
      maintenance_interval: (item.maintenance_interval || 30).toString(),  // Fix: Add default value before toString
      rental_price: item.rental_price?.toString() || suggestedPrice.toString()
    });
    setShowEditDialog(true);
  };

  // Function to automatically update price when type changes
  const handleTypeChangeInEdit = (newType) => {
    // Find the tariff for this type
    const tariff = tariffs.find(t => t.item_type === newType);
    const suggestedPrice = tariff?.day_1 || tariff?.days_1 || 0;
    
    // Update both type and price automatically (no confirmation)
    setEditingItem({ 
      ...editingItem, 
      item_type: newType,
      rental_price: suggestedPrice.toString()
    });
  };

  const updateItem = async () => {
    if (!editingItem.internal_code || !editingItem.brand || !editingItem.size) {
      toast.error("Completa todos los campos obligatorios (Código Interno, Marca, Talla)");
      return;
    }
    
    try {
      await axios.put(`${API}/items/${editingItem.id}`, {
        barcode: editingItem.barcode,
        barcode_2: editingItem.barcode_2 || "",
        internal_code: editingItem.internal_code,
        serial_number: editingItem.serial_number || "",
        item_type: editingItem.item_type,
        brand: editingItem.brand,
        model: editingItem.model,
        size: editingItem.size,
        binding: editingItem.binding || "",
        purchase_price: parseFloat(editingItem.purchase_price) || 0,
        rental_price: parseFloat(editingItem.rental_price) || 0,
        purchase_date: editingItem.purchase_date,
        location: editingItem.location || "",
        maintenance_interval: parseInt(editingItem.maintenance_interval) || 30,
        category: "STANDARD",  // Always STANDARD for individual items
        status: editingItem.status,  // Manual status override
        is_quick_add: editingItem.is_quick_add || false  // Quick add toggle
      }, {
        headers: { 'Authorization': `Bearer ${localStorage.getItem('token')}` }
      });
      toast.success("Artículo actualizado correctamente");
      setShowEditDialog(false);
      setEditingItem(null);
      loadItems(true);
    } catch (error) {
      console.error("Error al actualizar artículo:", error);
      console.error("Detalles del error:", error.response?.data);
      toast.error(error.response?.data?.detail || "Error al actualizar artículo");
    }
  };

  const openDeleteDialog = (item) => {
    setDeletingItem(item);
    setShowDeleteDialog(true);
  };

  const deleteItem = async () => {
    try {
      const response = await axios.delete(`${API}/items/${deletingItem.id}`, {
        headers: { 'Authorization': `Bearer ${localStorage.getItem('token')}` }
      });
      
      const action = response.data?.action;
      if (action === "hard_delete") {
        toast.success("Artículo eliminado permanentemente");
      } else if (action === "soft_delete") {
        toast.success("Artículo dado de baja (tiene historial de alquileres)");
      } else {
        toast.success("Artículo eliminado correctamente");
      }
      
      setShowDeleteDialog(false);
      setDeletingItem(null);
      
      // CRITICAL: Force full refresh from server - clear local state first
      setItems([]);
      await loadItems(true);
      
      // VERIFICATION: Check if item still exists in the refreshed list
      const stillExists = items.find(i => i.id === deletingItem.id);
      if (stillExists && stillExists.status !== "deleted") {
        console.error("WARNING: Item may not have been deleted properly");
        toast.error("Error de sincronización. Recargando...");
        window.location.reload();
      }
    } catch (error) {
      toast.error(error.response?.data?.detail || "Error al eliminar artículo");
    }
  };

  // MULTI-SELECT FUNCTIONS
  const toggleSelectItem = (itemId) => {
    setSelectedItems(prev => {
      const newSet = new Set(prev);
      if (newSet.has(itemId)) {
        newSet.delete(itemId);
      } else {
        newSet.add(itemId);
      }
      return newSet;
    });
  };

  const toggleSelectAll = () => {
    if (selectedItems.size === filteredItems.length) {
      setSelectedItems(new Set());
    } else {
      setSelectedItems(new Set(filteredItems.map(item => item.id)));
    }
  };

  const clearSelection = () => {
    setSelectedItems(new Set());
  };

  // BULK DELETE FUNCTION - Processes all items even if some fail
  const bulkDeleteItems = async () => {
    if (selectedItems.size === 0) return;
    
    setBulkDeleting(true);
    const results = { success: 0, softDeleted: 0, failed: 0, failedIds: [] };
    const itemsToDelete = Array.from(selectedItems);
    
    // 🚦 RATE LIMITING: Process in batches to avoid 429 errors
    const BATCH_SIZE = 5; // Process 5 items at a time
    const DELAY_MS = 500; // Wait 500ms between batches
    
    const sleep = (ms) => new Promise(resolve => setTimeout(resolve, ms));
    
    console.log(`[BULK DELETE] Processing ${itemsToDelete.length} items in batches of ${BATCH_SIZE}`);
    
    // Process items in batches
    for (let i = 0; i < itemsToDelete.length; i += BATCH_SIZE) {
      const batch = itemsToDelete.slice(i, i + BATCH_SIZE);
      const batchNum = Math.floor(i / BATCH_SIZE) + 1;
      const totalBatches = Math.ceil(itemsToDelete.length / BATCH_SIZE);
      
      console.log(`[BULK DELETE] Processing batch ${batchNum}/${totalBatches} (${batch.length} items)`);
      
      // Process current batch in parallel
      const deletePromises = batch.map(async (itemId) => {
        try {
          const response = await axios.delete(`${API}/items/${itemId}`, {
            headers: { 'Authorization': `Bearer ${localStorage.getItem('token')}` }
          });
          
          if (response.data?.action === "hard_delete") {
            return { status: "success", itemId };
          } else if (response.data?.action === "soft_delete") {
            return { status: "soft_delete", itemId };
          }
          return { status: "success", itemId };
        } catch (error) {
          console.error(`Failed to delete item ${itemId}:`, error.response?.data?.detail);
          return { 
            status: "failed", 
            itemId, 
            reason: error.response?.data?.detail || "Error desconocido" 
          };
        }
      });
      
      // Wait for current batch to complete
      const batchResults = await Promise.all(deletePromises);
      
      // Count results
      for (const result of batchResults) {
        if (result.status === "success") {
          results.success++;
        } else if (result.status === "soft_delete") {
          results.softDeleted++;
        } else {
          results.failed++;
          results.failedIds.push(result.itemId);
        }
      }
      
      // Wait before processing next batch (except for the last batch)
      if (i + BATCH_SIZE < itemsToDelete.length) {
        console.log(`[BULK DELETE] Waiting ${DELAY_MS}ms before next batch...`);
        await sleep(DELAY_MS);
      }
    }
    
    console.log(`[BULK DELETE] Completed: ${results.success} success, ${results.softDeleted} soft-deleted, ${results.failed} failed`);
    
    setBulkDeleting(false);
    setShowBulkDeleteDialog(false);
    setSelectedItems(new Set());
    
    // Show summary
    const messages = [];
    if (results.success > 0) messages.push(`${results.success} eliminados`);
    if (results.softDeleted > 0) messages.push(`${results.softDeleted} dados de baja`);
    if (results.failed > 0) messages.push(`${results.failed} con errores`);
    
    if (results.success > 0 || results.softDeleted > 0) {
      toast.success(`Operación completada: ${messages.join(', ')}`);
    } else {
      toast.error(`Error: ${messages.join(', ')}`);
    }
    
    // CRITICAL: Force complete refresh - clear state and reload
    setItems([]);
    await loadItems(true);
    
    // VERIFICATION: Check if any deleted items are still in the list
    setTimeout(async () => {
      const currentItems = await itemApi.getAll({});
      const stillPresent = results.success > 0 && currentItems.data.some(item => 
        itemsToDelete.includes(item.id) && !results.failedIds.includes(item.id)
      );
      
      if (stillPresent) {
        console.error("SYNC ERROR: Some items were not properly deleted");
        toast.error("Error de sincronización detectado. Recargando página...");
        window.location.reload();
      }
    }, 500);
  };

  const createNewItemType = async () => {
    if (!newTypeName.trim()) {
      toast.error("Ingresa un nombre para el nuevo tipo");
      return;
    }

    try {
      const response = await axios.post(`${API}/item-types`, {
        value: newTypeName.toLowerCase().replace(/\s+/g, '_'),
        label: newTypeName.trim()
      }, {
        headers: { 'Authorization': `Bearer ${localStorage.getItem('token')}` }
      });

      toast.success(`Tipo "${newTypeName}" creado correctamente`);
      setShowAddTypeDialog(false);
      setNewTypeName("");
      
      // Reload types and set the new type as selected
      await loadItemTypes();
      setNewItem({ ...newItem, item_type: response.data.value });
      
    } catch (error) {
      toast.error(error.response?.data?.detail || "Error al crear tipo");
    }
  };

  const confirmDeleteItemType = async () => {
    if (!deleteTypeData) return;
    const { typeId, typeName, forceDelete, reassignTo } = deleteTypeData;

    try {
      // Build URL with query params if needed
      let url = `${API}/item-types/${typeId}`;
      const params = new URLSearchParams();
      if (forceDelete) params.append('force', 'true');
      if (reassignTo) params.append('reassign_to', reassignTo);
      if (params.toString()) url += `?${params.toString()}`;
      
      const response = await axios.delete(url, {
        headers: { 'Authorization': `Bearer ${localStorage.getItem('token')}` }
      });

      const data = response.data;
      if (data.deleted_ghost_items) {
        toast.success(`✅ Tipo "${typeName}" eliminado. ${data.deleted_ghost_items} artículos fantasma eliminados.`);
      } else if (data.reassigned) {
        toast.success(`✅ Tipo "${typeName}" eliminado. ${data.reassigned} artículos reasignados.`);
      } else {
        toast.success(`✅ Tipo "${typeName}" eliminado correctamente`);
      }
      
      // Reload types to update all dropdowns
      await loadItemTypes();
      await loadItems(true);
      
    } catch (error) {
      const errorDetail = error.response?.data?.detail;
      
      // Handle structured error response
      if (typeof errorDetail === 'object' && errorDetail.error) {
        const { error: errorMsg, ghost_items, soft_deleted, active_items, suggestion } = errorDetail;
        
        if (ghost_items > 0 || soft_deleted > 0) {
          // Artículos fantasma detectados - ofrecer eliminar con force
          const total = (ghost_items || 0) + (soft_deleted || 0);
          const confirmForce = window.confirm(
            `⚠️ ${errorMsg}\n\n` +
            `Se encontraron ${total} artículos fantasma (archivados/eliminados).\n\n` +
            `¿Deseas eliminarlos automáticamente junto con este tipo?`
          );
          if (confirmForce) {
            setDeleteTypeData({ ...deleteTypeData, forceDelete: true });
            // Re-trigger delete with force
            setTimeout(() => confirmDeleteItemType(), 100);
            return;
          }
        } else if (active_items > 0) {
          // Artículos activos - ofrecer reasignar
          const reassignType = window.prompt(
            `⚠️ ${errorMsg}\n\n` +
            `Escribe el VALOR del tipo al que quieres reasignar estos artículos\n` +
            `(ej: "esqui_salomon_", "bota_atomic_"):\n\n` +
            `Deja vacío para cancelar.`
          );
          if (reassignType && reassignType.trim()) {
            setDeleteTypeData({ ...deleteTypeData, reassignTo: reassignType.trim(), forceDelete: true });
            setTimeout(() => confirmDeleteItemType(), 100);
            return;
          }
        }
        toast.error(errorMsg, { duration: 6000 });
      } else {
        toast.error(typeof errorDetail === 'string' ? errorDetail : "Error al eliminar tipo");
      }
    } finally {
      setDeleteTypeData(null);
    }
  };

  return (
    <div className="p-6 lg:p-8" data-testid="inventory-page">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 mb-6">
        <h1 className="text-3xl font-bold text-slate-900" style={{ fontFamily: 'Plus Jakarta Sans' }}>
          Inventario
        </h1>
        <div className="flex flex-wrap gap-2">
          <Button variant="outline" onClick={() => setShowImportDialog(true)} data-testid="import-csv-btn">
            <Upload className="h-4 w-4 mr-2" />
            Importar
          </Button>
          <Button variant="outline" onClick={exportCSV} data-testid="export-csv-btn">
            <Download className="h-4 w-4 mr-2" />
            Exportar
          </Button>
          <Button variant="outline" onClick={() => setShowGenerateDialog(true)} data-testid="generate-barcodes-btn">
            <Barcode className="h-4 w-4 mr-2" />
            Generar Códigos
          </Button>
          <Button onClick={() => setShowAddDialog(true)} data-testid="add-item-btn">
            <Plus className="h-4 w-4 mr-2" />
            Añadir Artículo
          </Button>
        </div>
      </div>

      {/* Filters */}
      <Card className="border-slate-200 mb-6">
        <CardContent className="pt-6">
          <div className="flex flex-col gap-4">
            {/* Profitability Toggle */}
            <div className="flex items-center justify-between flex-wrap gap-4">
              <Button
                variant={showProfitability ? "default" : "outline"}
                onClick={() => {
                  const newMode = !showProfitability;
                  setShowProfitability(newMode);
                  // Set default sort to ROI desc when entering profitability mode
                  if (newMode && !sortBy) {
                    setSortBy('roi_desc');
                  }
                }}
                className={`gap-2 ${showProfitability ? "bg-emerald-600 hover:bg-emerald-700" : ""}`}
                data-testid="toggle-profitability"
              >
                <BarChart3 className="h-4 w-4" />
                {showProfitability ? "Modo Rentabilidad Activo" : "Ver Rentabilidad"}
              </Button>
              
              {showProfitability && (
                <Select value={sortBy || "roi_desc"} onValueChange={(v) => setSortBy(v)}>
                  <SelectTrigger className="w-52 h-10">
                    <ArrowUpDown className="h-4 w-4 mr-2" />
                    <SelectValue placeholder="Ordenar por..." />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="roi_desc">Mayor ROI (%)</SelectItem>
                    <SelectItem value="roi_asc">Menor ROI (%)</SelectItem>
                    <SelectItem value="profit">Mayor Beneficio</SelectItem>
                    <SelectItem value="profit_asc">Menor Beneficio</SelectItem>
                    <SelectItem value="revenue">Más Ingresos</SelectItem>
                  </SelectContent>
                </Select>
              )}
              
              {/* Date Range Filter for Profitability Mode */}
              {showProfitability && (
                <div className="flex gap-2 items-center">
                  <div className="flex flex-col gap-1">
                    <Label className="text-xs text-slate-500">Desde</Label>
                    <Input
                      type="date"
                      value={profitabilityDateRange.start}
                      onChange={(e) => setProfitabilityDateRange({...profitabilityDateRange, start: e.target.value})}
                      className="h-10 w-40"
                    />
                  </div>
                  <div className="flex flex-col gap-1">
                    <Label className="text-xs text-slate-500">Hasta</Label>
                    <Input
                      type="date"
                      value={profitabilityDateRange.end}
                      onChange={(e) => setProfitabilityDateRange({...profitabilityDateRange, end: e.target.value})}
                      className="h-10 w-40"
                    />
                  </div>
                  {(profitabilityDateRange.start || profitabilityDateRange.end) && (
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => setProfitabilityDateRange({start: "", end: ""})}
                      className="mt-5"
                    >
                      <X className="h-4 w-4" />
                    </Button>
                  )}
                </div>
              )}
            </div>

            {/* Profitability Summary */}
            {showProfitability && profitabilitySummary && (
              <div className="grid grid-cols-2 md:grid-cols-5 gap-4 p-4 bg-slate-50 rounded-lg border border-slate-200">
                <div className="text-center">
                  <p className="text-xs text-slate-500">Artículos</p>
                  <p className="text-xl font-bold text-slate-900">{profitabilitySummary.total_items}</p>
                </div>
                <div className="text-center">
                  <p className="text-xs text-slate-500">Coste Total</p>
                  <p className="text-xl font-bold text-slate-900">€{profitabilitySummary.total_cost.toLocaleString()}</p>
                </div>
                <div className="text-center">
                  <p className="text-xs text-slate-500">Ingresos Totales</p>
                  <p className="text-xl font-bold text-emerald-600">€{profitabilitySummary.total_revenue.toLocaleString()}</p>
                </div>
                <div className="text-center">
                  <p className="text-xs text-slate-500">Beneficio Neto</p>
                  <p className={`text-xl font-bold ${profitabilitySummary.total_profit >= 0 ? 'text-emerald-600' : 'text-red-600'}`}>
                    €{profitabilitySummary.total_profit.toLocaleString()}
                  </p>
                </div>
                <div className="text-center">
                  <p className="text-xs text-slate-500">Amortizados</p>
                  <p className="text-xl font-bold text-blue-600">
                    {profitabilitySummary.amortized_count} ({profitabilitySummary.amortized_percent}%)
                  </p>
                </div>
              </div>
            )}

            {/* Standard Filters */}
            <div className="flex flex-wrap gap-4">
              <form onSubmit={handleSearch} className="flex gap-2 flex-1 min-w-[200px]">
                <div className="relative flex-1">
                  <Input
                    ref={mainSearchRef}
                    placeholder="Buscar por código, marca o modelo..."
                    value={searchTerm}
                    onChange={(e) => setSearchTerm(e.target.value)}
                    className={`h-11 pr-10 ${globalScannerActive ? 'ring-2 ring-emerald-400 bg-emerald-500/10' : ''}`}
                    data-testid="inventory-search"
                  />
                  {globalScannerActive && (
                    <div className="absolute right-3 top-1/2 -translate-y-1/2">
                      <Radio className="h-4 w-4 text-emerald-500 animate-pulse" />
                    </div>
                  )}
                </div>
                <Button type="submit" className="h-11">
                  <Search className="h-4 w-4" />
                </Button>
              </form>
              <div className="flex gap-2">
                <Select value={filterStatus} onValueChange={setFilterStatus}>
                  <SelectTrigger className="w-40 h-11" data-testid="filter-status">
                    <SelectValue placeholder="Estado" />
                  </SelectTrigger>
                  <SelectContent>
                    {STATUS_OPTIONS.map(opt => (
                      <SelectItem key={opt.value} value={opt.value}>{opt.label}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
                <Select value={filterType} onValueChange={setFilterType}>
                  <SelectTrigger className="w-40 h-11" data-testid="filter-type">
                    <SelectValue placeholder="Tipo" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">Todos</SelectItem>
                    {itemTypes.map(type => (
                      <SelectItem key={type.value} value={type.value}>{type.label}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>
          </div>
        </CardContent>
      </Card>

      {/* Items Table */}
      <Card className="border-slate-200">
        <CardHeader className="pb-3">
          <div className="flex items-center justify-between">
            <CardTitle className="text-lg flex items-center gap-2">
              <Package className="h-5 w-5 text-slate-500" />
              Artículos ({items.length} de {totalItems})
            </CardTitle>
            
            {/* Column Configuration Button - Only show in normal mode */}
            {!showProfitability && (
              <Popover open={showColumnConfig} onOpenChange={setShowColumnConfig}>
                <PopoverTrigger asChild>
                  <Button variant="outline" size="sm" className="gap-2" data-testid="column-config-btn">
                    <Settings2 className="h-4 w-4" />
                    Columnas
                  </Button>
                </PopoverTrigger>
                <PopoverContent className="w-72" align="end">
                  <div className="space-y-3">
                    <div className="flex items-center justify-between">
                      <h4 className="font-semibold text-sm">Configurar Columnas</h4>
                      <Button variant="ghost" size="sm" onClick={resetColumnConfig} className="h-8 text-xs">
                        <RotateCcw className="h-3 w-3 mr-1" />
                        Restaurar
                      </Button>
                    </div>
                    <p className="text-xs text-slate-500">
                      Arrastra las cabeceras para reordenar. Marca/desmarca para mostrar/ocultar.
                    </p>
                    <div className="space-y-1 max-h-64 overflow-y-auto">
                      {ALL_COLUMNS.map((col) => (
                        <label
                          key={col.id}
                          className={`flex items-center gap-2 p-2 rounded hover:bg-slate-50 cursor-pointer ${
                            col.required ? 'opacity-70' : ''
                          }`}
                        >
                          <Checkbox
                            checked={visibleColumns.includes(col.id)}
                            onCheckedChange={() => toggleColumnVisibility(col.id)}
                            disabled={col.required}
                            data-testid={`col-toggle-${col.id}`}
                          />
                          <span className="text-sm flex-1">{col.label}</span>
                          {col.required && (
                            <span className="text-xs text-slate-400">(fija)</span>
                          )}
                          {visibleColumns.includes(col.id) ? (
                            <Eye className="h-3 w-3 text-emerald-500" />
                          ) : (
                            <EyeOff className="h-3 w-3 text-slate-300" />
                          )}
                        </label>
                      ))}
                    </div>
                    <div className="pt-2 border-t text-xs text-slate-500">
                      {visibleColumns.length} de {ALL_COLUMNS.length} columnas visibles
                    </div>
                  </div>
                </PopoverContent>
              </Popover>
            )}
          </div>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="flex justify-center py-12">
              <Loader2 className="h-8 w-8 animate-spin text-primary" />
            </div>
          ) : items.length === 0 ? (
            <div className="text-center py-12 text-slate-500">
              <Package className="h-12 w-12 mx-auto mb-3 opacity-50" />
              <p>No se encontraron artículos</p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              {/* BULK DELETE BUTTON */}
              {selectedItems.size > 0 && (
                <div className="mb-4 p-3 bg-red-50 border border-red-200 rounded-lg flex items-center justify-between">
                  <div className="flex items-center gap-3">
                    <Badge className="bg-red-600 text-white px-3 py-1">
                      {selectedItems.size} seleccionado{selectedItems.size !== 1 ? 's' : ''}
                    </Badge>
                    <Button variant="ghost" size="sm" onClick={clearSelection}>
                      Cancelar selección
                    </Button>
                  </div>
                  <Button 
                    variant="destructive"
                    onClick={() => setShowBulkDeleteDialog(true)}
                    className="font-bold"
                  >
                    <Trash2 className="h-4 w-4 mr-2" />
                    ELIMINAR SELECCIONADOS
                  </Button>
                </div>
              )}
              {/* ============ MODO RENTABILIDAD: TABLA SIMPLIFICADA ============ */}
              {showProfitability ? (
                <div className="overflow-x-auto border rounded-lg">
                  <Table>
                    <TableHeader>
                      <TableRow className="bg-slate-50">
                        <TableHead className="font-bold">Código Interno</TableHead>
                        <TableHead className="font-bold">Artículo</TableHead>
                        <TableHead className="text-right font-bold">Coste Adquisición</TableHead>
                        <TableHead className="text-right font-bold">Total Generado</TableHead>
                        <TableHead className="text-right font-bold">Beneficio Neto</TableHead>
                        <TableHead className="text-right font-bold">ROI (%)</TableHead>
                        <TableHead className="text-center font-bold">Días de Uso</TableHead>
                        <TableHead className="text-center font-bold">Estado ROI</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {filteredItems.map((item) => {
                        const cost = item.purchase_price || 0;
                        const revenue = item.total_revenue || 0;
                        const profit = revenue - cost;
                        const roi = cost > 0 ? ((profit / cost) * 100) : 0;
                        const isRentable = profit > 0;
                        
                        return (
                          <TableRow key={item.id} className="hover:bg-slate-50">
                            {/* CÓDIGO INTERNO */}
                            <TableCell>
                              <span className="font-mono text-sm font-semibold text-primary">
                                {item.internal_code || '-'}
                              </span>
                            </TableCell>
                            
                            {/* ARTÍCULO */}
                            <TableCell>
                              <div className="flex flex-col">
                                <span className="font-semibold text-slate-900">
                                  {item.is_generic ? item.name : `${item.brand} ${item.model}`}
                                </span>
                                <span className="text-xs text-slate-500">
                                  {item.size && `Talla: ${item.size}`}
                                </span>
                              </div>
                            </TableCell>
                            
                            {/* COSTE ADQUISICIÓN */}
                            <TableCell className="text-right font-mono">
                              €{cost.toFixed(2)}
                            </TableCell>
                            
                            {/* TOTAL GENERADO */}
                            <TableCell className="text-right font-mono font-bold text-emerald-600">
                              €{revenue.toFixed(2)}
                            </TableCell>
                            
                            {/* BENEFICIO NETO */}
                            <TableCell className={`text-right font-mono font-bold ${profit >= 0 ? 'text-emerald-600' : 'text-red-600'}`}>
                              €{profit.toFixed(2)}
                            </TableCell>
                            
                            {/* ROI % */}
                            <TableCell className={`text-right font-bold text-lg ${roi >= 0 ? 'text-emerald-600' : 'text-red-600'}`}>
                              {roi.toFixed(1)}%
                            </TableCell>
                            
                            {/* DÍAS DE USO */}
                            <TableCell className="text-center">
                              <Badge variant="outline" className="font-mono">
                                {item.days_used || 0} días
                              </Badge>
                            </TableCell>
                            
                            {/* ESTADO ROI */}
                            <TableCell className="text-center">
                              <Badge className={isRentable ? 'bg-emerald-600 text-white border-0' : 'bg-red-500 text-white border-0'}>
                                {isRentable ? '✓ Rentable' : '⏳ Amortizando'}
                              </Badge>
                            </TableCell>
                          </TableRow>
                        );
                      })}
                    </TableBody>
                  </Table>
                </div>
              ) : (
                /* ============ MODO NORMAL: TABLA ESTÁNDAR ============ */
              <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
                <Table>
                  <TableHeader>
                    <TableRow>
                      {/* CHECKBOX COLUMN */}
                      <TableHead className="w-12 text-center">
                        <Checkbox 
                          checked={filteredItems.length > 0 && selectedItems.size === filteredItems.length}
                          onCheckedChange={toggleSelectAll}
                          aria-label="Seleccionar todos"
                        />
                      </TableHead>
                      <SortableContext items={orderedVisibleColumns.map(c => c.id)} strategy={horizontalListSortingStrategy}>
                        {orderedVisibleColumns.map((col) => (
                          <SortableHeader key={col.id} id={col.id} width={col.width}>
                            {col.label}
                          </SortableHeader>
                        ))}
                      </SortableContext>
                      <TableHead className="text-right w-24">Acciones</TableHead>
                    </TableRow>
                  </TableHeader>
                <TableBody>
                  {filteredItems.map((item) => {
                    const usesRemaining = (item.maintenance_interval || 30) - (item.days_used || 0);
                    const needsMaintenance = usesRemaining <= 0;
                    const isSelected = selectedItems.has(item.id);
                    
                    // Cell render function
                    const renderCell = (colId) => {
                      switch(colId) {
                        case 'internal_code':
                          return item.is_generic ? (
                            <div>
                              <span className="font-semibold text-emerald-700">{item.name}</span>
                              <Badge variant="outline" className="ml-2 text-xs bg-amber-500/10 text-amber-700">Genérico</Badge>
                            </div>
                          ) : (
                            <span className="font-mono text-sm font-bold text-primary">{item.internal_code || '-'}</span>
                          );
                        case 'barcode':
                          return item.is_generic ? <span className="text-xs text-slate-400">N/A</span> : <span className="font-mono text-xs text-slate-500">{item.barcode || '-'}</span>;
                        case 'barcode_2':
                          return item.is_generic ? <span className="text-xs text-slate-400">N/A</span> : <span className="font-mono text-xs text-slate-500">{item.barcode_2 || '-'}</span>;
                        case 'serial_number':
                          return item.is_generic ? <span className="text-xs text-slate-400">N/A</span> : <span className="font-mono text-xs text-slate-500">{item.serial_number || '-'}</span>;
                        case 'item_type':
                          return <Badge variant="outline">{itemTypes.find(t => t.value === item.item_type)?.label || item.item_type}</Badge>;
                        case 'brand_model':
                          return item.is_generic ? <span className="text-slate-400">-</span> : <span className="font-medium">{item.brand} {item.model}</span>;
                        case 'size':
                          return item.is_generic ? '-' : item.size;
                        case 'binding':
                          return item.is_generic ? '-' : <span className="text-sm text-slate-600">{item.binding || '-'}</span>;
                        // Category field eliminated - no longer displayed
                        case 'category':
                          return null;
                        case 'status':
                          return item.is_generic ? (
                            <Badge className={item.stock_available > 0 ? "bg-emerald-600 text-white border-0" : "bg-red-500 text-white border-0"}>
                              {item.stock_available > 0 ? 'Disponible' : 'Agotado'}
                            </Badge>
                          ) : getStatusBadge(item.status);
                        case 'stock':
                          return item.is_generic ? (
                            <div className="text-center">
                              <span className="font-bold text-lg text-emerald-600">{item.stock_available}</span>
                              <span className="text-slate-400 text-xs">/{item.stock_total}</span>
                            </div>
                          ) : <span className="text-slate-400">-</span>;
                        case 'location':
                          return <span className="text-sm">{item.location || '-'}</span>;
                        case 'days_used':
                          return item.is_generic ? '-' : <span className="text-center">{item.days_used || 0}</span>;
                        case 'maintenance':
                          return item.is_generic ? <span className="text-slate-400">N/A</span> : needsMaintenance ? (
                            <Badge variant="destructive" className="animate-pulse"><AlertCircle className="h-3 w-3 mr-1" />¡MANT!</Badge>
                          ) : (
                            <Badge variant="outline" className="bg-emerald-500/10 text-emerald-700">{usesRemaining} usos</Badge>
                          );
                        case 'purchase_price':
                          return <span className="font-mono">€{(item.purchase_price || 0).toFixed(0)}</span>;
                        case 'rental_price':
                          return item.is_generic && item.rental_price ? (
                            <span className="font-mono text-emerald-600">€{item.rental_price.toFixed(2)}/d</span>
                          ) : '-';
                        case 'purchase_date':
                          return <span className="text-xs">{item.purchase_date || '-'}</span>;
                        default:
                          return '-';
                      }
                    };
                    
                    return (
                      <TableRow key={item.id} className={`hover:bg-slate-50 ${isSelected ? 'bg-blue-500/10' : ''}`}>
                        {/* CHECKBOX */}
                        <TableCell className="text-center">
                          <Checkbox 
                            checked={isSelected}
                            onCheckedChange={() => toggleSelectItem(item.id)}
                            aria-label={`Seleccionar ${item.internal_code || item.barcode}`}
                          />
                        </TableCell>
                        {orderedVisibleColumns.map((col) => (
                          <TableCell key={col.id}>{renderCell(col.id)}</TableCell>
                        ))}
                        <TableCell className="text-right">
                          <div className="flex justify-end gap-1">
                            {/* Profitability Button */}
                            <Button
                              variant="ghost"
                              size="icon"
                              onClick={() => loadItemProfitability(item)}
                              className="h-8 w-8 text-emerald-600 hover:text-emerald-700 hover:bg-emerald-500/10"
                              title="Ver Rentabilidad"
                              data-testid={`profit-btn-${item.id}`}
                            >
                              <BarChart3 className="h-4 w-4" />
                            </Button>
                            <Button
                              variant="ghost"
                              size="icon"
                              onClick={() => openEditDialog(item)}
                              className="h-8 w-8"
                            >
                              <Edit2 className="h-4 w-4" />
                            </Button>
                            <Button
                              variant="ghost"
                              size="icon"
                              onClick={() => openDeleteDialog(item)}
                              className="h-8 w-8 text-red-600 hover:text-red-700 hover:bg-red-50"
                            >
                              <Trash2 className="h-4 w-4" />
                            </Button>
                          </div>
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
              </DndContext>
              )}
              {/* FIN CONDICIONAL showProfitability */}
              
              {/* Infinite Scroll Loading Indicator */}
              {!showProfitability && loadingMore && (
                <div className="flex justify-center py-8">
                  <Loader2 className="h-6 w-6 animate-spin text-primary" />
                  <span className="ml-2 text-slate-600">Cargando más artículos...</span>
                </div>
              )}
              
              {/* Infinite Scroll Observer Target */}
              {!showProfitability && hasMore && !loading && (
                <div ref={observerTarget} className="h-10 flex justify-center items-center">
                  {!loadingMore && (
                    <span className="text-xs text-slate-400">Scroll para cargar más</span>
                  )}
                </div>
              )}
              
              {/* End of List Indicator */}
              {!showProfitability && !hasMore && items.length > 0 && (
                <div className="py-6 text-center text-slate-500 text-sm border-t border-slate-200 mt-4">
                  <Badge variant="outline" className="bg-slate-50">
                    Fin de la lista - {totalItems} artículo{totalItems !== 1 ? 's' : ''} en total
                  </Badge>
                </div>
              )}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Add Item Dialog */}
      <Dialog open={showAddDialog} onOpenChange={(open) => {
        setShowAddDialog(open);
        if (!open) {
          // Reset scanner mode when closing dialog
          setScannerMode(false);
          setSavedCount(0);
        }
      }}>
        <DialogContent className={`sm:max-w-lg max-h-[90vh] overflow-y-auto transition-all duration-300 ${
          scannerFeedback === 'success' ? 'ring-4 ring-emerald-400 bg-emerald-500/10/50' : 
          scannerFeedback === 'duplicate' ? 'ring-4 ring-amber-400 bg-amber-500/10/50' : 
          scannerFeedback === 'error' ? 'ring-4 ring-red-400 bg-red-50/50' : ''
        }`}>
          <DialogHeader>
            <div className="flex items-center justify-between">
              <DialogTitle>Añadir Artículo</DialogTitle>
              {/* SCANNER MODE BADGE */}
              {scannerMode && (
                <Badge className="bg-emerald-600 text-white animate-pulse gap-1">
                  <Zap className="h-3 w-3" />
                  ESCÁNER: {savedCount} guardados
                </Badge>
              )}
            </div>
          </DialogHeader>
          
          {/* SCANNER MODE TOGGLE - Only for regular items */}
          {!newItem.is_generic && (
            <div className={`p-3 rounded-lg border transition-all duration-200 ${
              scannerMode 
                ? 'bg-emerald-500/20 border-emerald-400' 
                : 'bg-slate-50 border-slate-200'
            }`}>
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-3">
                  <Barcode className={`h-5 w-5 ${scannerMode ? 'text-emerald-600' : 'text-slate-500'}`} />
                  <div>
                    <Label className="text-sm font-semibold cursor-pointer">
                      Modo Entrada Rápida por Escáner
                    </Label>
                    <p className="text-xs text-slate-600">
                      {scannerMode 
                        ? "✓ Al escanear se guardará automáticamente y limpiará el formulario" 
                        : "Activa para añadir artículos en serie sin usar el ratón"}
                    </p>
                  </div>
                </div>
                <Button
                  variant={scannerMode ? "default" : "outline"}
                  size="sm"
                  onClick={toggleScannerMode}
                  className={scannerMode ? "bg-emerald-600 hover:bg-emerald-700" : ""}
                  data-testid="scanner-mode-toggle"
                >
                  {scannerMode ? (
                    <>
                      <Check className="h-4 w-4 mr-1" />
                      ACTIVO
                    </>
                  ) : (
                    <>
                      <Zap className="h-4 w-4 mr-1" />
                      Activar
                    </>
                  )}
                </Button>
              </div>
              {scannerMode && scannerSaving && (
                <div className="mt-2 flex items-center gap-2 text-emerald-700">
                  <Loader2 className="h-4 w-4 animate-spin" />
                  <span className="text-sm">Guardando...</span>
                </div>
              )}
            </div>
          )}
          
          <div className="space-y-4 py-4">
            {/* Toggle: Generic vs Traceable */}
            <div className="p-3 bg-amber-500/10 rounded-lg border border-amber-200">
              <div className="flex items-center gap-3">
                <Checkbox
                  id="is_generic"
                  checked={newItem.is_generic}
                  onCheckedChange={(checked) => setNewItem({ 
                    ...newItem, 
                    is_generic: checked,
                    // Clear traceability fields when switching to generic
                    internal_code: checked ? "" : newItem.internal_code,
                    barcode: checked ? "" : newItem.barcode,
                    serial_number: checked ? "" : newItem.serial_number,
                    brand: checked ? "" : newItem.brand,
                    model: checked ? "" : newItem.model
                  })}
                  className="h-5 w-5"
                  data-testid="generic-item-checkbox"
                />
                <div>
                  <Label htmlFor="is_generic" className="text-sm font-semibold cursor-pointer">
                    Artículo Genérico (Sin numeración)
                  </Label>
                  <p className="text-xs text-amber-700">
                    Gestión por cantidad/stock. Sin códigos individuales.
                  </p>
                </div>
              </div>
            </div>

            {/* Generic Item Fields */}
            {newItem.is_generic ? (
              <>
                <div className="p-3 bg-emerald-500/10 rounded-lg border border-emerald-200">
                  <p className="text-xs font-semibold text-emerald-700 uppercase mb-3">Datos del Artículo Genérico</p>
                  <div className="space-y-3">
                    <div>
                      <Label className="text-sm font-semibold">Nombre del Artículo *</Label>
                      <Input
                        value={newItem.name}
                        onChange={(e) => setNewItem({ ...newItem, name: e.target.value })}
                        placeholder="Ej: Casco Adulto, Bastones Aluminio..."
                        className="h-11 mt-1 border-2 border-emerald-300 focus:border-emerald-500"
                        data-testid="generic-item-name"
                        autoFocus
                      />
                    </div>
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <Label className="text-sm font-semibold">Tipo *</Label>
                        <Select 
                          value={newItem.item_type} 
                          onValueChange={(v) => setNewItem({ ...newItem, item_type: v })}
                        >
                          <SelectTrigger className="h-11 mt-1" data-testid="generic-item-type">
                            <SelectValue placeholder="Seleccionar tipo" />
                          </SelectTrigger>
                          <SelectContent>
                            {itemTypes.length === 0 ? (
                              <div className="p-2 text-sm text-slate-500 text-center">
                                No hay tipos creados
                              </div>
                            ) : (
                              itemTypes.map(type => (
                                <SelectItem key={type.value} value={type.value}>
                                  {type.label}
                                </SelectItem>
                              ))
                            )}
                            <div className="border-t my-1"></div>
                            <button
                              onClick={(e) => {
                                e.preventDefault();
                                setShowAddTypeDialog(true);
                              }}
                              className="w-full flex items-center gap-2 px-2 py-2 text-sm hover:bg-slate-100 rounded text-primary font-medium"
                            >
                              <Plus className="h-4 w-4" />
                              Añadir nuevo tipo
                            </button>
                          </SelectContent>
                        </Select>
                      </div>
                      <div>
                        <Label className="text-sm font-semibold">Stock Total *</Label>
                        <Input
                          type="number"
                          min="1"
                          value={newItem.stock_total}
                          onChange={(e) => setNewItem({ ...newItem, stock_total: e.target.value })}
                          placeholder="Ej: 50"
                          className="h-11 mt-1 text-lg font-bold border-2 border-emerald-300"
                          data-testid="generic-item-stock"
                        />
                      </div>
                    </div>
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <Label className="text-sm font-semibold">Precio Alquiler (€/día) *</Label>
                        <Input
                          type="number"
                          step="0.01"
                          value={newItem.rental_price}
                          onChange={(e) => setNewItem({ ...newItem, rental_price: e.target.value })}
                          placeholder="Ej: 5.00"
                          className="h-11 mt-1"
                          data-testid="generic-item-rental-price"
                        />
                      </div>
                      <div>
                        <Label className="text-sm">Precio Coste (€) opcional</Label>
                        <Input
                          type="number"
                          step="0.01"
                          value={newItem.purchase_price}
                          onChange={(e) => setNewItem({ ...newItem, purchase_price: e.target.value })}
                          placeholder="Coste unitario"
                          className="h-11 mt-1"
                        />
                      </div>
                    </div>
                    <div>
                      <Label className="text-sm">Ubicación</Label>
                      <Input
                        value={newItem.location}
                        onChange={(e) => setNewItem({ ...newItem, location: e.target.value })}
                        placeholder="Ej: Estante cascos"
                        className="h-11 mt-1"
                      />
                    </div>
                  </div>
                </div>
              </>
            ) : (
              <>
                {/* Regular Item Fields (with traceability) */}
                <div className={`p-3 rounded-lg border transition-all duration-200 ${
                  scannerMode ? 'bg-emerald-500/10 border-emerald-300' : 'bg-slate-50 border-slate-200'
                }`}>
                  <p className="text-xs font-semibold text-slate-500 uppercase mb-3 flex items-center gap-2">
                    Identificación
                    {scannerMode && (
                      <span className="text-emerald-600 text-[10px] font-normal">
                        (Escanea y pulsa Enter para guardar automáticamente)
                      </span>
                    )}
                  </p>
                  <div className="grid grid-cols-3 gap-3">
                    <div>
                      <Label className="text-sm font-semibold">Código Interno *</Label>
                      <Input
                        ref={internalCodeInputRef}
                        value={newItem.internal_code}
                        onChange={(e) => setNewItem({ ...newItem, internal_code: e.target.value.toUpperCase() })}
                        onKeyDown={(e) => handleScannerEnter(e, 'internal_code')}
                        placeholder={scannerMode ? "Escanea aquí..." : "SKI-001"}
                        className={`h-10 mt-1 font-mono font-semibold text-sm border-2 ${
                          scannerMode 
                            ? 'border-emerald-400 focus:border-emerald-600 bg-white' 
                            : 'border-primary/50 focus:border-primary'
                        }`}
                        data-testid="new-item-internal-code"
                        autoFocus={!scannerMode}
                        disabled={scannerSaving}
                      />
                    </div>
                    <div>
                      <Label className="text-sm">Cód. Barras {scannerMode && <span className="text-emerald-600">⚡</span>}</Label>
                      <Input
                        ref={barcodeInputRef}
                        value={newItem.barcode}
                        onChange={(e) => setNewItem({ ...newItem, barcode: e.target.value })}
                        onKeyDown={(e) => handleScannerEnter(e, 'barcode')}
                        placeholder={scannerMode ? "📡 Escanea aquí..." : "Auto-genera"}
                        className={`h-10 mt-1 font-mono text-sm ${
                          scannerMode 
                            ? 'border-2 border-emerald-400 focus:border-emerald-600 bg-white' 
                            : ''
                        }`}
                        data-testid="new-item-barcode"
                        autoFocus={scannerMode}
                        disabled={scannerSaving}
                      />
                    </div>
                    <div>
                      <Label className="text-sm">Cód. Barras 2 {scannerMode && <span className="text-emerald-600">⚡</span>}</Label>
                      <Input
                        ref={barcode2InputRef}
                        value={newItem.barcode_2}
                        onChange={(e) => setNewItem({ ...newItem, barcode_2: e.target.value })}
                        onKeyDown={(e) => handleScannerEnter(e, 'barcode_2')}
                        placeholder={scannerMode ? "📡 Escanea aquí..." : "Escanear código secundario..."}
                        className={`h-10 mt-1 font-mono text-sm ${
                          scannerMode 
                            ? 'border-2 border-emerald-400 focus:border-emerald-600 bg-white' 
                            : ''
                        }`}
                        data-testid="new-item-barcode-2"
                        disabled={scannerSaving}
                      />
                    </div>
                    <div>
                      <Label className="text-sm">Nº Serie</Label>
                      <Input
                        value={newItem.serial_number}
                        onChange={(e) => setNewItem({ ...newItem, serial_number: e.target.value })}
                        placeholder="Fabricante"
                        className="h-10 mt-1 font-mono text-sm"
                        data-testid="new-item-serial"
                        disabled={scannerSaving}
                      />
                    </div>
                  </div>
                </div>
                
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <Label>Tipo *</Label>
                    <div className="flex gap-2 mt-1">
                      <Select 
                        value={newItem.item_type} 
                        onValueChange={(v) => setNewItem({ ...newItem, item_type: v })}
                      >
                        <SelectTrigger className="h-11 flex-1" data-testid="new-item-type">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {itemTypes.map(type => (
                            <div 
                              key={type.value}
                              className="flex items-center justify-between hover:bg-slate-100 rounded"
                            >
                              <SelectItem 
                                value={type.value}
                                className="flex-1 cursor-pointer"
                              >
                                <div className="flex items-center gap-2">
                                  {type.label}
                                </div>
                              </SelectItem>
                              <Button
                                variant="ghost"
                                size="sm"
                                className="h-8 w-8 p-0 hover:bg-red-50 hover:text-red-600"
                                onClick={(e) => {
                                  e.preventDefault();
                                  e.stopPropagation();
                                  setDeleteTypeData({ typeId: type.id, typeName: type.label });
                                }}
                                title="Eliminar tipo"
                              >
                                <Trash2 className="h-3.5 w-3.5" />
                              </Button>
                            </div>
                          ))}
                          <div className="border-t my-1"></div>
                          <button
                            onClick={(e) => {
                              e.preventDefault();
                              setShowAddTypeDialog(true);
                            }}
                            className="w-full flex items-center gap-2 px-2 py-2 text-sm hover:bg-slate-100 rounded text-primary font-medium"
                          >
                            <Plus className="h-4 w-4" />
                            Añadir nuevo tipo
                          </button>
                        </SelectContent>
                      </Select>
                    </div>
                  </div>
                  {/* CAMPO CATEGORÍA/GAMA ELIMINADO - Se asigna automáticamente "MEDIA" por defecto */}
                </div>
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <Label>Marca *</Label>
                    <Input
                      value={newItem.brand}
                      onChange={(e) => setNewItem({ ...newItem, brand: e.target.value })}
                      className="h-11 mt-1"
                      data-testid="new-item-brand"
                    />
                  </div>
                  <div>
                    <Label>Modelo</Label>
                    <Input
                      value={newItem.model}
                      onChange={(e) => setNewItem({ ...newItem, model: e.target.value })}
                      className="h-11 mt-1"
                      data-testid="new-item-model"
                    />
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <Label>Talla *</Label>
                    <Input
                      value={newItem.size}
                      onChange={(e) => setNewItem({ ...newItem, size: e.target.value })}
                      className="h-11 mt-1"
                      data-testid="new-item-size"
                    />
                  </div>
                  <div>
                    <Label>Fijación</Label>
                    <Input
                      value={newItem.binding}
                      onChange={(e) => setNewItem({ ...newItem, binding: e.target.value })}
                      placeholder="Ej: Marker Griffon 13"
                      className="h-11 mt-1"
                      data-testid="new-item-binding"
                    />
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-4">
                  <div>
                    <Label>Precio Coste (€)</Label>
                    <Input
                      type="number"
                      value={newItem.purchase_price}
                      onChange={(e) => setNewItem({ ...newItem, purchase_price: e.target.value })}
                      className="h-11 mt-1"
                      data-testid="new-item-price"
                    />
                  </div>
                  <div>
                    <Label>Mantenimiento cada (días)</Label>
                    <Input
                      type="number"
                      value={newItem.maintenance_interval}
                      onChange={(e) => setNewItem({ ...newItem, maintenance_interval: e.target.value })}
                      className="h-11 mt-1"
                      data-testid="new-item-maintenance"
                    />
                  </div>
                </div>
                <div>
                  <Label>Ubicación</Label>
                  <Input
                    value={newItem.location}
                    onChange={(e) => setNewItem({ ...newItem, location: e.target.value })}
                    className="h-11 mt-1"
                    placeholder="Ej: Estante A1"
                    data-testid="new-item-location"
                  />
                </div>
              </>
            )}
          </div>
          <DialogFooter className="flex-col sm:flex-row gap-2">
            {/* Scanner mode info */}
            {scannerMode && savedCount > 0 && (
              <div className="flex-1 text-left">
                <Badge variant="outline" className="bg-emerald-500/10 text-emerald-700 border-emerald-300">
                  <Check className="h-3 w-3 mr-1" />
                  {savedCount} artículo{savedCount !== 1 ? 's' : ''} guardado{savedCount !== 1 ? 's' : ''} en esta sesión
                </Badge>
              </div>
            )}
            <div className="flex gap-2">
              <Button 
                variant="outline" 
                onClick={() => {
                  setShowAddDialog(false);
                  setScannerMode(false);
                  setSavedCount(0);
                }}
              >
                {scannerMode ? "Terminar" : "Cancelar"}
              </Button>
              {!scannerMode && (
                <Button onClick={createItem} data-testid="save-item-btn" disabled={scannerSaving}>
                  {newItem.is_generic ? "Guardar Artículo Genérico" : "Guardar Artículo"}
                </Button>
              )}
            </div>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Import Dialog - Universal Importer */}
      <Dialog open={showImportDialog} onOpenChange={closeImportDialog}>
        <DialogContent className="max-w-4xl max-h-[90vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <FileSpreadsheet className="h-6 w-6 text-primary" />
              Importar Inventario
            </DialogTitle>
            <DialogDescription>
              Importa artículos desde un archivo CSV o Excel
            </DialogDescription>
          </DialogHeader>

          {/* Step Indicator */}
          <div className="flex items-center justify-center gap-2 py-4">
            {[1, 2, 3, 4].map((step) => (
              <div key={step} className="flex items-center">
                <div className={`w-8 h-8 rounded-full flex items-center justify-center text-sm font-semibold ${
                  importStep >= step 
                    ? 'bg-primary text-white' 
                    : 'bg-slate-200 text-slate-500'
                }`}>
                  {importStep > step ? <CheckCircle className="h-5 w-5" /> : step}
                </div>
                {step < 4 && (
                  <div className={`w-12 h-1 mx-1 ${
                    importStep > step ? 'bg-primary' : 'bg-slate-200'
                  }`} />
                )}
              </div>
            ))}
          </div>

          {/* Step 1: File Upload */}
          {importStep === 1 && (
            <div className="py-6">
              <div 
                className="border-2 border-dashed border-slate-300 rounded-xl p-12 text-center hover:border-primary hover:bg-slate-50 transition-colors cursor-pointer"
                onClick={() => importFileRef.current?.click()}
              >
                <input
                  ref={importFileRef}
                  type="file"
                  accept=".csv,.xls,.xlsx"
                  onChange={handleImportFileSelect}
                  className="hidden"
                  data-testid="import-inventory-file-input"
                />
                <Upload className="h-12 w-12 mx-auto text-slate-400 mb-4" />
                <p className="text-lg font-semibold text-slate-700">
                  Arrastra o haz clic para seleccionar
                </p>
                <p className="text-sm text-slate-500 mt-2">
                  Formatos aceptados: CSV, XLS, XLSX
                </p>
                {importLoading && (
                  <div className="mt-4">
                    <Loader2 className="h-6 w-6 animate-spin mx-auto text-primary" />
                    <p className="text-sm text-slate-500 mt-2">Procesando archivo...</p>
                  </div>
                )}
              </div>
              
              <div className="mt-6 p-4 bg-blue-500/10 rounded-lg border border-blue-200">
                <p className="text-sm text-blue-800 font-medium mb-2">💡 Consejos para la importación:</p>
                <ul className="text-sm text-blue-700 space-y-1">
                  <li>• La primera fila debe contener los nombres de las columnas</li>
                  <li>• Campos obligatorios: Código Interno, Tipo de Artículo, Marca, Talla</li>
                  <li>• Los duplicados por código interno serán detectados automáticamente</li>
                </ul>
              </div>
              
              <div className="mt-4 p-4 bg-slate-50 rounded-lg">
                <Button onClick={downloadTemplate} variant="outline" className="w-full">
                  <Download className="h-4 w-4 mr-2" />
                  Descargar Plantilla Excel
                </Button>
              </div>
            </div>
          )}

          {/* Step 2: Column Mapping */}
          {importStep === 2 && (
            <div className="py-4 space-y-4">
              <div className="p-3 bg-amber-500/10 border border-amber-200 rounded-lg">
                <p className="text-sm text-amber-800">
                  <strong>📄 Archivo:</strong> {importFile?.name} ({importData.length} registros)
                </p>
              </div>

              <p className="text-sm text-slate-600">
                Asocia las columnas de tu archivo con los campos del sistema:
              </p>

              <div className="space-y-3 max-h-[400px] overflow-y-auto">
                {inventoryFields.map(field => (
                  <div key={field.value} className="flex items-center gap-4 p-3 rounded-lg bg-slate-50">
                    <div className="w-48 flex items-center gap-2">
                      <span className={`font-medium text-sm ${field.required ? 'text-slate-900' : 'text-slate-600'}`}>
                        {field.label}
                      </span>
                    </div>
                    <ArrowRight className="h-4 w-4 text-slate-400" />
                    <Select
                      value={columnMapping[field.value]?.toString() ?? "-1"}
                      onValueChange={(v) => setColumnMapping({
                        ...columnMapping,
                        [field.value]: v === "-1" ? -1 : parseInt(v)
                      })}
                    >
                      <SelectTrigger className="flex-1 h-11" data-testid={`mapping-inventory-${field.value}`}>
                        <SelectValue placeholder="Seleccionar columna..." />
                      </SelectTrigger>
                      <SelectContent>
                        <SelectItem value="-1">-- No importar --</SelectItem>
                        {fileColumns.map(col => (
                          <SelectItem key={col.index} value={col.index.toString()}>
                            {col.name}
                          </SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                ))}
              </div>

              <DialogFooter className="pt-4">
                <Button variant="outline" onClick={resetInventoryImport}>
                  Volver
                </Button>
                <Button onClick={goToInventoryPreview} data-testid="go-to-inventory-preview-btn">
                  Previsualizar
                  <ArrowRight className="h-4 w-4 ml-2" />
                </Button>
              </DialogFooter>
            </div>
          )}

          {/* Step 3: Preview */}
          {importStep === 3 && (
            <div className="py-4 space-y-4">
              <div className="p-3 bg-emerald-500/10 border border-emerald-200 rounded-lg">
                <p className="text-sm text-emerald-800">
                  <strong>✅ Vista previa:</strong> Mostrando las primeras 5 filas de {importData.length} registros
                </p>
              </div>

              <div className="overflow-x-auto border rounded-lg">
                <Table>
                  <TableHeader>
                    <TableRow className="bg-slate-100">
                      {inventoryFields.filter(f => columnMapping[f.value] !== undefined && columnMapping[f.value] !== -1).map(field => (
                        <TableHead key={field.value} className="font-semibold text-xs">
                          {field.label.replace(' *', '')}
                        </TableHead>
                      ))}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {getMappedInventoryPreview().map((row, idx) => (
                      <TableRow key={idx}>
                        {inventoryFields.filter(f => columnMapping[f.value] !== undefined && columnMapping[f.value] !== -1).map(field => (
                          <TableCell key={field.value} className="text-xs">
                            {row[field.value] || <span className="text-slate-400">-</span>}
                          </TableCell>
                        ))}
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>

              <div className="p-3 bg-blue-500/10 border border-blue-200 rounded-lg">
                <p className="text-sm text-blue-800">
                  <strong>📊 Resumen:</strong> Se importarán {importData.length} artículos. 
                  Los duplicados por código interno serán omitidos automáticamente.
                </p>
              </div>

              <DialogFooter className="pt-4">
                <Button variant="outline" onClick={() => setImportStep(2)}>
                  Volver al Mapeo
                </Button>
                <Button 
                  onClick={executeInventoryImport} 
                  disabled={importLoading}
                  className="bg-emerald-600 hover:bg-emerald-700"
                  data-testid="execute-inventory-import-btn"
                >
                  {importLoading ? (
                    <>
                      <Loader2 className="h-4 w-4 animate-spin mr-2" />
                      Importando...
                    </>
                  ) : (
                    <>
                      <Upload className="h-4 w-4 mr-2" />
                      Importar {importData.length} Artículos
                    </>
                  )}
                </Button>
              </DialogFooter>
            </div>
          )}

          {/* Step 4: Results */}
          {importStep === 4 && importResult && (
            <div className="py-6 space-y-6">
              <div className="text-center">
                {importResult.imported > 0 ? (
                  <CheckCircle className="h-16 w-16 mx-auto text-emerald-500 mb-4" />
                ) : (
                  <XCircle className="h-16 w-16 mx-auto text-orange-500 mb-4" />
                )}
                <h3 className="text-2xl font-bold text-slate-900">
                  Importación Completada
                </h3>
              </div>

              <div className="grid grid-cols-3 gap-4">
                <Card className="border-emerald-200 bg-emerald-500/10">
                  <CardContent className="pt-6 text-center">
                    <p className="text-3xl font-bold text-emerald-600">{importResult.imported || 0}</p>
                    <p className="text-sm text-emerald-700 mt-1">Importados</p>
                  </CardContent>
                </Card>
                <Card className="border-amber-200 bg-amber-500/10">
                  <CardContent className="pt-6 text-center">
                    <p className="text-3xl font-bold text-amber-600">{importResult.duplicates || 0}</p>
                    <p className="text-sm text-amber-700 mt-1">Duplicados (omitidos)</p>
                  </CardContent>
                </Card>
                <Card className="border-red-200 bg-red-50">
                  <CardContent className="pt-6 text-center">
                    <p className="text-3xl font-bold text-red-600">{importResult.errors || 0}</p>
                    <p className="text-sm text-red-700 mt-1">Errores</p>
                  </CardContent>
                </Card>
              </div>

              {importResult.duplicate_codes && importResult.duplicate_codes.length > 0 && (
                <div className="p-4 bg-amber-500/10 border border-amber-200 rounded-lg">
                  <p className="text-sm font-medium text-amber-800 mb-2">Códigos duplicados omitidos:</p>
                  <div className="flex flex-wrap gap-2">
                    {importResult.duplicate_codes.slice(0, 10).map((code, idx) => (
                      <Badge key={idx} variant="outline" className="bg-white font-mono">
                        {code}
                      </Badge>
                    ))}
                    {importResult.duplicate_codes.length > 10 && (
                      <Badge variant="secondary">
                        +{importResult.duplicate_codes.length - 10} más
                      </Badge>
                    )}
                  </div>
                </div>
              )}

              <DialogFooter>
                <Button onClick={closeImportDialog} className="w-full" data-testid="close-inventory-import-btn">
                  Cerrar
                </Button>
              </DialogFooter>
            </div>
          )}
        </DialogContent>
      </Dialog>

      {/* Generate Barcodes Dialog */}
      <Dialog open={showGenerateDialog} onOpenChange={setShowGenerateDialog}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Generar Códigos de Barras</DialogTitle>
            <DialogDescription>
              Genera códigos únicos para nuevos artículos
            </DialogDescription>
          </DialogHeader>
          
          <div className="space-y-4 py-4">
            <div className="grid grid-cols-2 gap-4">
              <div>
                <Label>Prefijo</Label>
                <Select value={barcodePrefix} onValueChange={setBarcodePrefix}>
                  <SelectTrigger className="h-11 mt-1">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="SKI">SKI (Esquís)</SelectItem>
                    <SelectItem value="SNB">SNB (Snowboard)</SelectItem>
                    <SelectItem value="BOT">BOT (Botas)</SelectItem>
                    <SelectItem value="CAS">CAS (Cascos)</SelectItem>
                    <SelectItem value="BAS">BAS (Bastones)</SelectItem>
                  </SelectContent>
                </Select>
              </div>
              <div>
                <Label>Cantidad</Label>
                <Input
                  type="number"
                  min="1"
                  max="50"
                  value={barcodeCount}
                  onChange={(e) => setBarcodeCount(parseInt(e.target.value) || 1)}
                  className="h-11 mt-1"
                />
              </div>
            </div>
            
            <Button onClick={generateBarcodes} className="w-full">
              <Barcode className="h-4 w-4 mr-2" />
              Generar Códigos
            </Button>
            
            {generatedBarcodes.length > 0 && (
              <div className="mt-4 space-y-2 max-h-48 overflow-y-auto">
                {generatedBarcodes.map((barcode) => (
                  <div key={barcode} className="flex items-center justify-between p-2 bg-slate-50 rounded-lg">
                    <span className="font-mono text-sm">{barcode}</span>
                    <div className="flex gap-1">
                      <Button variant="ghost" size="icon" onClick={() => copyBarcode(barcode)}>
                        <Copy className="h-4 w-4" />
                      </Button>
                      <Button variant="ghost" size="sm" onClick={() => selectGeneratedBarcode(barcode)}>
                        Usar
                      </Button>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
          
          <DialogFooter>
            <Button variant="outline" onClick={() => {
              setShowGenerateDialog(false);
              setGeneratedBarcodes([]);
            }}>
              Cerrar
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Edit Item Dialog */}
      {editingItem && (
        <Dialog open={showEditDialog} onOpenChange={setShowEditDialog}>
          <DialogContent className="sm:max-w-lg">
            <DialogHeader>
              <DialogTitle>Editar Artículo</DialogTitle>
            </DialogHeader>
            <div className="space-y-4 py-4">
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <Label className="text-base font-semibold">Código Interno * <span className="text-primary">🏷️</span></Label>
                  <Input
                    value={editingItem.internal_code || ""}
                    onChange={(e) => setEditingItem({ ...editingItem, internal_code: e.target.value.toUpperCase() })}
                    placeholder="Ej: SKI-G-001"
                    className="h-11 mt-1 font-mono font-semibold text-base border-2 border-primary/50 focus:border-primary"
                  />
                  <p className="text-xs text-primary font-medium mt-1">Tu numeración principal de tienda</p>
                </div>
                <div>
                  <Label>Código de Barras</Label>
                  <Input
                    value={editingItem.barcode}
                    onChange={(e) => setEditingItem({ ...editingItem, barcode: e.target.value })}
                    className="h-11 mt-1 font-mono"
                  />
                  <p className="text-xs text-slate-500 mt-1">Para escaneo con lector</p>
                </div>
                <div>
                  <Label>Código de Barras 2</Label>
                  <Input
                    value={editingItem.barcode_2 || ""}
                    onChange={(e) => setEditingItem({ ...editingItem, barcode_2: e.target.value })}
                    placeholder="Escanear código secundario..."
                    className="h-11 mt-1 font-mono"
                  />
                  <p className="text-xs text-slate-500 mt-1">Segunda etiqueta (opcional)</p>
                </div>
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <Label>Tipo *</Label>
                  <Select 
                    value={editingItem.item_type} 
                    onValueChange={handleTypeChangeInEdit}
                  >
                    <SelectTrigger className="h-11 mt-1">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {itemTypes.map(type => (
                        <div 
                          key={type.value}
                          className="flex items-center justify-between hover:bg-slate-100 rounded"
                        >
                          <SelectItem 
                            value={type.value}
                            className="flex-1 cursor-pointer"
                          >
                            <div className="flex items-center gap-2">
                              {type.label}
                            </div>
                          </SelectItem>
                          <Button
                            variant="ghost"
                            size="sm"
                            className="h-8 w-8 p-0 hover:bg-red-50 hover:text-red-600"
                            onClick={(e) => {
                              e.preventDefault();
                              e.stopPropagation();
                              setDeleteTypeData({ typeId: type.id, typeName: type.label });
                            }}
                            title="Eliminar tipo"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </Button>
                        </div>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div>
                  <Label>Estado</Label>
                  <Select 
                    value={editingItem.status || "available"} 
                    onValueChange={(value) => setEditingItem({ ...editingItem, status: value })}
                  >
                    <SelectTrigger className="h-11 mt-1">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="available">
                        <div className="flex items-center gap-2">
                          <span className="w-2 h-2 rounded-full bg-emerald-500"></span>
                          Disponible
                        </div>
                      </SelectItem>
                      <SelectItem value="rented">
                        <div className="flex items-center gap-2">
                          <span className="w-2 h-2 rounded-full bg-blue-500"></span>
                          Alquilado
                        </div>
                      </SelectItem>
                      <SelectItem value="maintenance">
                        <div className="flex items-center gap-2">
                          <span className="w-2 h-2 rounded-full bg-yellow-500"></span>
                          Mantenimiento
                        </div>
                      </SelectItem>
                      <SelectItem value="retired">
                        <div className="flex items-center gap-2">
                          <span className="w-2 h-2 rounded-full bg-slate-400"></span>
                          Retirado / Baja
                        </div>
                      </SelectItem>
                    </SelectContent>
                  </Select>
                  <p className="text-xs text-slate-500 mt-1">Cambiar estado manualmente</p>
                </div>
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <Label>Precio Alquiler (€/día)</Label>
                  <Input
                    type="number"
                    value={editingItem.rental_price || ""}
                    onChange={(e) => setEditingItem({ ...editingItem, rental_price: e.target.value })}
                    className="h-11 mt-1"
                    placeholder="Auto"
                  />
                  <p className="text-xs text-slate-500 mt-1">Se actualiza automáticamente según tipo</p>
                </div>
                <div>
                  <Label>Precio Coste (€)</Label>
                  <Input
                    type="number"
                    value={editingItem.purchase_price}
                    onChange={(e) => setEditingItem({ ...editingItem, purchase_price: e.target.value })}
                    className="h-11 mt-1"
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <Label>Marca *</Label>
                  <Input
                    value={editingItem.brand}
                    onChange={(e) => setEditingItem({ ...editingItem, brand: e.target.value })}
                    className="h-11 mt-1"
                  />
                </div>
                <div>
                  <Label>Modelo *</Label>
                  <Input
                    value={editingItem.model}
                    onChange={(e) => setEditingItem({ ...editingItem, model: e.target.value })}
                    className="h-11 mt-1"
                  />
                </div>
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div>
                  <Label>Talla *</Label>
                  <Input
                    value={editingItem.size}
                    onChange={(e) => setEditingItem({ ...editingItem, size: e.target.value })}
                    className="h-11 mt-1"
                  />
                </div>
                <div>
                  <Label>Mantenimiento cada (días)</Label>
                  <Input
                    type="number"
                    value={editingItem.maintenance_interval}
                    onChange={(e) => setEditingItem({ ...editingItem, maintenance_interval: e.target.value })}
                    className="h-11 mt-1"
                  />
                </div>
              </div>
              <div>
                <Label>Ubicación</Label>
                <Input
                  value={editingItem.location}
                  onChange={(e) => setEditingItem({ ...editingItem, location: e.target.value })}
                  className="h-11 mt-1"
                  placeholder="Ej: Estante A1"
                />
              </div>
              
              {/* Quick Add Toggle */}
              <div className="flex items-center justify-between p-3 bg-blue-500/10 border border-blue-200 rounded-lg">
                <div className="flex items-center gap-2">
                  <Zap className="h-5 w-5 text-blue-600" />
                  <div>
                    <Label className="text-blue-900 font-medium cursor-pointer" htmlFor="quick-add-toggle">
                      Mostrar en "Añadir Rápido"
                    </Label>
                    <p className="text-xs text-blue-600">Aparecerá como botón en Nuevo Alquiler</p>
                  </div>
                </div>
                <Checkbox
                  id="quick-add-toggle"
                  checked={editingItem.is_quick_add || false}
                  onCheckedChange={(checked) => setEditingItem({ ...editingItem, is_quick_add: checked })}
                  className="h-6 w-6"
                />
              </div>
            </div>
            <DialogFooter>
              <Button variant="outline" onClick={() => {
                setShowEditDialog(false);
                setEditingItem(null);
              }}>
                Cancelar
              </Button>
              <Button onClick={updateItem}>
                Guardar Cambios
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}

      {/* Delete Confirmation Dialog */}
      {deletingItem && (
        <Dialog open={showDeleteDialog} onOpenChange={setShowDeleteDialog}>
          <DialogContent className="sm:max-w-md">
            <DialogHeader>
              <DialogTitle>Eliminar Artículo</DialogTitle>
              <DialogDescription>
                ¿Estás seguro de que quieres eliminar este artículo?
              </DialogDescription>
            </DialogHeader>
            <div className="py-4">
              <div className="bg-slate-50 rounded-lg p-4 space-y-2">
                <p className="font-mono font-medium">{deletingItem.barcode}</p>
                <p className="text-sm text-slate-600">
                  {deletingItem.brand} {deletingItem.model} - {deletingItem.size}
                </p>
              </div>
              {deletingItem.status === 'rented' && (
                <div className="mt-4 p-3 bg-red-50 border border-red-200 rounded-lg flex items-start gap-2">
                  <AlertCircle className="h-5 w-5 text-red-600 mt-0.5 flex-shrink-0" />
                  <p className="text-sm text-red-700">
                    No se puede eliminar este artículo porque está actualmente alquilado.
                  </p>
                </div>
              )}
            </div>
            <DialogFooter>
              <Button variant="outline" onClick={() => {
                setShowDeleteDialog(false);
                setDeletingItem(null);
              }}>
                Cancelar
              </Button>
              <Button
                variant="destructive"
                onClick={deleteItem}
                disabled={deletingItem.status === 'rented'}
              >
                <Trash2 className="h-4 w-4 mr-2" />
                Eliminar
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
      
      {/* BULK DELETE CONFIRMATION DIALOG */}
      <Dialog open={showBulkDeleteDialog} onOpenChange={setShowBulkDeleteDialog}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-red-600">
              <AlertTriangle className="h-5 w-5" />
              Confirmar Eliminación Masiva
            </DialogTitle>
            <DialogDescription>
              Esta acción eliminará los artículos seleccionados de forma permanente.
            </DialogDescription>
          </DialogHeader>
          <div className="py-4">
            <div className="bg-red-50 border border-red-200 rounded-lg p-4 text-center">
              <p className="text-3xl font-bold text-red-600 mb-2">{selectedItems.size}</p>
              <p className="text-sm text-red-700">artículo{selectedItems.size !== 1 ? 's' : ''} seleccionado{selectedItems.size !== 1 ? 's' : ''}</p>
            </div>
            <div className="mt-4 p-3 bg-amber-500/10 border border-amber-200 rounded-lg">
              <p className="text-xs text-amber-800">
                <strong>Nota:</strong> Los artículos con historial de alquileres serán dados de baja (no eliminados) para mantener las estadísticas.
              </p>
            </div>
          </div>
          <DialogFooter className="gap-2">
            <Button variant="outline" onClick={() => setShowBulkDeleteDialog(false)} disabled={bulkDeleting}>
              Cancelar
            </Button>
            <Button 
              variant="destructive" 
              onClick={bulkDeleteItems}
              disabled={bulkDeleting}
              className="font-bold"
            >
              {bulkDeleting ? (
                <>
                  <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                  Procesando...
                </>
              ) : (
                <>
                  <Trash2 className="h-4 w-4 mr-2" />
                  ELIMINAR {selectedItems.size} ARTÍCULO{selectedItems.size !== 1 ? 'S' : ''}
                </>
              )}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
      
      {/* Add New Type Dialog */}
      <Dialog open={showAddTypeDialog} onOpenChange={setShowAddTypeDialog}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2">
              <Plus className="h-5 w-5 text-primary" />
              Añadir Nuevo Tipo de Artículo
            </DialogTitle>
            <DialogDescription>
              Crea un nuevo tipo personalizado que se guardará en tu inventario
            </DialogDescription>
          </DialogHeader>
          
          <div className="space-y-4 py-4">
            <div>
              <Label>Nombre del Tipo *</Label>
              <Input
                value={newTypeName}
                onChange={(e) => setNewTypeName(e.target.value)}
                placeholder="Ej: Snowblade, Trineo, Protecciones..."
                className="mt-2 h-11"
                autoFocus
                onKeyPress={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault();
                    createNewItemType();
                  }
                }}
              />
              <p className="text-xs text-slate-500 mt-2">
                Este tipo aparecerá en el desplegable para futuros artículos y en los filtros del sistema
              </p>
            </div>

            <div className="p-3 rounded-lg bg-blue-500/10 border border-blue-200">
              <p className="text-sm text-blue-700">
                <strong>💡 Consejo:</strong> Usa nombres descriptivos y únicos para facilitar la identificación
              </p>
            </div>
          </div>

          <DialogFooter>
            <Button variant="outline" onClick={() => {
              setShowAddTypeDialog(false);
              setNewTypeName("");
            }}>
              Cancelar
            </Button>
            <Button onClick={createNewItemType} disabled={!newTypeName.trim()}>
              <Plus className="h-4 w-4 mr-2" />
              Crear Tipo
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* Modal de Confirmación para Eliminar Tipo */}
      <Dialog open={!!deleteTypeData} onOpenChange={() => setDeleteTypeData(null)}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-red-600">
              <Trash2 className="h-5 w-5" />
              Eliminar Tipo de Artículo
            </DialogTitle>
            <DialogDescription>
              ¿Estás seguro de que deseas eliminar el tipo &quot;{deleteTypeData?.typeName}&quot;?
              <br /><br />
              <span className="text-amber-600">
                Si hay artículos usando este tipo, no se podrá eliminar.
              </span>
            </DialogDescription>
          </DialogHeader>
          <DialogFooter className="gap-2 sm:gap-0">
            <Button variant="outline" onClick={() => setDeleteTypeData(null)}>
              Cancelar
            </Button>
            <Button 
              variant="destructive"
              onClick={confirmDeleteItemType}
            >
              Sí, Eliminar
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      {/* ============ PROFITABILITY MODAL - VISUAL DASHBOARD ============ */}
      <Dialog open={showProfitModal} onOpenChange={setShowProfitModal}>
        <DialogContent className="sm:max-w-4xl max-h-[90vh] overflow-y-auto" data-testid="profitability-modal">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-xl">
              <BarChart3 className="h-6 w-6 text-emerald-600" />
              Dashboard de Rentabilidad
            </DialogTitle>
            {selectedItemForProfit && (
              <DialogDescription className="text-lg font-semibold text-slate-800">
                {selectedItemForProfit.brand} {selectedItemForProfit.model}
                {selectedItemForProfit.internal_code && (
                  <span className="ml-2 font-mono text-sm bg-slate-100 px-2 py-1 rounded">
                    {selectedItemForProfit.internal_code}
                  </span>
                )}
              </DialogDescription>
            )}
          </DialogHeader>
          
          {loadingProfit ? (
            <div className="flex flex-col items-center justify-center py-16">
              <Loader2 className="h-12 w-12 animate-spin text-emerald-600 mb-4" />
              <p className="text-slate-500">Calculando rentabilidad...</p>
            </div>
          ) : itemProfitData ? (
            <div className="space-y-6 py-4">
              {/* Warning if no purchase price */}
              {!itemProfitData.has_purchase_price && (
                <div className="p-4 bg-amber-500/10 border-2 border-amber-300 rounded-xl flex items-start gap-3">
                  <AlertTriangle className="h-6 w-6 text-amber-600 flex-shrink-0 mt-0.5" />
                  <div>
                    <p className="text-base font-semibold text-amber-800">⚠️ Coste de compra no registrado</p>
                    <p className="text-sm text-amber-700 mt-1">
                      Edita el producto para añadir su precio de compra y ver la curva de amortización real.
                    </p>
                  </div>
                </div>
              )}
              
              {/* ========== 4 KPI CARDS ========== */}
              <div className="grid grid-cols-4 gap-4">
                {/* ROI Actual */}
                <div className="p-5 rounded-xl bg-gradient-to-br from-purple-500 to-purple-600 border-0 text-center shadow-lg">
                  <div className="flex items-center justify-center gap-2 mb-2">
                    <Target className="h-5 w-5 text-white" />
                    <p className="text-xs text-white/90 font-bold uppercase tracking-wide">ROI Actual</p>
                  </div>
                  <p className="text-3xl font-black text-white">
                    {Math.min(itemProfitData.amortization_percent || 0, 999).toFixed(0)}%
                  </p>
                  <p className="text-xs text-white/80 mt-1">recuperado</p>
                </div>
                
                {/* Coste de Inversión */}
                <div className="p-5 rounded-xl bg-gradient-to-br from-red-500 to-red-600 border-0 text-center shadow-lg">
                  <div className="flex items-center justify-center gap-2 mb-2">
                    <DollarSign className="h-5 w-5 text-white" />
                    <p className="text-xs text-white/90 font-bold uppercase tracking-wide">Inversión</p>
                  </div>
                  <p className="text-3xl font-black text-white">
                    €{(itemProfitData.purchase_price || 0).toLocaleString()}
                  </p>
                  <p className="text-xs text-white/80 mt-1">coste inicial</p>
                </div>
                
                {/* Ingresos Totales */}
                <div className="p-5 rounded-xl bg-gradient-to-br from-emerald-500 to-emerald-600 border-0 text-center shadow-lg">
                  <div className="flex items-center justify-center gap-2 mb-2">
                    <TrendingUp className="h-5 w-5 text-white" />
                    <p className="text-xs text-white/90 font-bold uppercase tracking-wide">Ingresos</p>
                  </div>
                  <p className="text-3xl font-black text-white">
                    €{(itemProfitData.total_revenue || 0).toLocaleString()}
                  </p>
                  <p className="text-xs text-white/80 mt-1">acumulados</p>
                </div>
                
                {/* Beneficio Neto */}
                <div className={`p-5 rounded-xl border-0 text-center shadow-lg ${
                  itemProfitData.net_profit >= 0 
                    ? 'bg-gradient-to-br from-green-500 to-green-600' 
                    : 'bg-gradient-to-br from-orange-500 to-orange-600'
                }`}>
                  <div className="flex items-center justify-center gap-2 mb-2">
                    {itemProfitData.net_profit >= 0 ? (
                      <CheckCircle className="h-5 w-5 text-white" />
                    ) : (
                      <AlertCircle className="h-5 w-5 text-white" />
                    )}
                    <p className={`text-xs font-bold uppercase tracking-wide text-white/90`}>Beneficio</p>
                  </div>
                  <p className={`text-3xl font-black text-white`}>
                    {itemProfitData.net_profit >= 0 ? '+' : ''}€{Math.abs(itemProfitData.net_profit || 0).toLocaleString()}
                  </p>
                  <p className={`text-xs mt-1 text-white/80`}>{itemProfitData.net_profit >= 0 ? 'beneficio neto' : 'pendiente'}</p>
                </div>
              </div>
              
              {/* ========== AMORTIZATION CHART ========== */}
              <div className="p-5 rounded-xl bg-white border-2 border-slate-200 shadow-sm">
                <div className="flex items-center justify-between mb-4">
                  <h3 className="text-lg font-bold text-slate-800 flex items-center gap-2">
                    <Activity className="h-5 w-5 text-blue-600" />
                    Curva de Amortización
                  </h3>
                  {itemProfitData.is_amortized && (
                    <Badge className="bg-emerald-500 text-white px-3 py-1 text-sm">
                      ✓ AMORTIZADO
                    </Badge>
                  )}
                </div>
                
                {/* Generate chart data from rental history */}
                {(() => {
                  const purchasePrice = itemProfitData.purchase_price || 0;
                  const rentals = itemProfitData.rental_history || [];
                  
                  // Build cumulative data
                  let chartData = [];
                  let cumulativeRevenue = 0;
                  
                  // Start point (purchase)
                  const purchaseDate = selectedItemForProfit?.purchase_date || 
                    (rentals.length > 0 ? rentals[rentals.length - 1]?.date : new Date().toISOString().split('T')[0]);
                  
                  chartData.push({
                    date: 'Compra',
                    ingresos: 0,
                    coste: purchasePrice,
                    label: 'Inicio'
                  });
                  
                  // Add rental points (sorted by date, oldest first)
                  const sortedRentals = [...rentals].reverse();
                  sortedRentals.forEach((rental, idx) => {
                    cumulativeRevenue += (rental.revenue || 0);
                    chartData.push({
                      date: rental.date ? rental.date.substring(5) : `Alq ${idx + 1}`, // MM-DD format
                      ingresos: Math.round(cumulativeRevenue * 100) / 100,
                      coste: purchasePrice,
                      label: rental.customer?.substring(0, 10) || `Alquiler ${idx + 1}`
                    });
                  });
                  
                  // If no rentals, add a "today" point
                  if (rentals.length === 0) {
                    chartData.push({
                      date: 'Hoy',
                      ingresos: 0,
                      coste: purchasePrice,
                      label: 'Sin alquileres'
                    });
                  }
                  
                  // Find break-even point
                  const breakEvenIndex = chartData.findIndex(d => d.ingresos >= purchasePrice);
                  
                  return (
                    <div className="h-[280px] w-full">
                      <ResponsiveContainer width="100%" height="100%">
                        <AreaChart data={chartData} margin={{ top: 10, right: 30, left: 10, bottom: 30 }}>
                          <defs>
                            <linearGradient id="colorIngresos" x1="0" y1="0" x2="0" y2="1">
                              <stop offset="5%" stopColor="#10b981" stopOpacity={0.3}/>
                              <stop offset="95%" stopColor="#10b981" stopOpacity={0}/>
                            </linearGradient>
                          </defs>
                          <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                          <XAxis 
                            dataKey="date" 
                            tick={{ fontSize: 11, fill: '#64748b' }}
                            axisLine={{ stroke: '#cbd5e1' }}
                          />
                          <YAxis 
                            tick={{ fontSize: 11, fill: '#64748b' }}
                            axisLine={{ stroke: '#cbd5e1' }}
                            tickFormatter={(value) => `€${value}`}
                          />
                          <Tooltip 
                            contentStyle={{ 
                              backgroundColor: '#1e293b', 
                              border: 'none', 
                              borderRadius: '8px',
                              color: 'white'
                            }}
                            formatter={(value, name) => [
                              `€${value.toFixed(2)}`, 
                              name === 'ingresos' ? '📈 Ingresos Acumulados' : '🎯 Coste Inversión'
                            ]}
                            labelFormatter={(label) => `📅 ${label}`}
                          />
                          <Legend 
                            verticalAlign="top" 
                            height={36}
                            formatter={(value) => value === 'ingresos' ? 'Ingresos Acumulados' : 'Coste de Inversión'}
                          />
                          
                          {/* Reference line for break-even */}
                          {purchasePrice > 0 && (
                            <ReferenceLine 
                              y={purchasePrice} 
                              stroke="#ef4444" 
                              strokeWidth={2}
                              strokeDasharray="5 5"
                              label={{ 
                                value: `Punto de Equilibrio: €${purchasePrice}`, 
                                position: 'right',
                                fill: '#ef4444',
                                fontSize: 11
                              }}
                            />
                          )}
                          
                          {/* Cost line (horizontal) */}
                          <Line 
                            type="monotone" 
                            dataKey="coste" 
                            stroke="#ef4444" 
                            strokeWidth={3}
                            dot={false}
                            name="coste"
                          />
                          
                          {/* Revenue area (ascending) */}
                          <Area
                            type="monotone"
                            dataKey="ingresos"
                            stroke="#10b981"
                            strokeWidth={3}
                            fill="url(#colorIngresos)"
                            name="ingresos"
                            dot={{ fill: '#10b981', strokeWidth: 2, r: 4 }}
                            activeDot={{ r: 6, stroke: '#10b981', strokeWidth: 2 }}
                          />
                        </AreaChart>
                      </ResponsiveContainer>
                    </div>
                  );
                })()}
                
                {/* Break-even status message */}
                <div className="mt-4 text-center p-3 rounded-lg bg-slate-50">
                  {itemProfitData.is_amortized ? (
                    <div className="flex items-center justify-center gap-2 text-emerald-600">
                      <CheckCircle className="h-6 w-6" />
                      <span className="text-lg font-bold">¡AMORTIZADO! Generando beneficios puros 🎉</span>
                    </div>
                  ) : itemProfitData.purchase_price > 0 ? (
                    <div className="text-slate-600">
                      <p className="text-sm">Progreso hacia el punto de equilibrio:</p>
                      <div className="flex items-center justify-center gap-4 mt-2">
                        <Progress 
                          value={Math.min(itemProfitData.amortization_percent || 0, 100)} 
                          className="h-3 w-64"
                        />
                        <span className="font-bold text-lg">
                          {Math.min(itemProfitData.amortization_percent || 0, 100).toFixed(1)}%
                        </span>
                      </div>
                      <p className="text-sm mt-2">
                        Faltan <span className="font-bold text-red-600">
                          €{Math.max(0, (itemProfitData.purchase_price - itemProfitData.total_revenue)).toFixed(2)}
                        </span> para recuperar la inversión
                      </p>
                    </div>
                  ) : (
                    <p className="text-sm text-amber-600">
                      ⚠️ Añade el coste de compra para ver el punto de equilibrio
                    </p>
                  )}
                </div>
              </div>
              
              {/* ========== USAGE RATIO ========== */}
              <div className="grid grid-cols-2 gap-4">
                {/* Rental Stats */}
                <div className="p-4 rounded-xl bg-blue-500/10 border-2 border-blue-200">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <Calendar className="h-5 w-5 text-blue-600" />
                      <span className="text-sm font-semibold text-blue-700">Total Alquileres</span>
                    </div>
                    <span className="text-3xl font-black text-blue-800">{itemProfitData.rental_count || 0}</span>
                  </div>
                </div>
                
                {/* Usage ratio */}
                <div className="p-4 rounded-xl bg-indigo-50 border-2 border-indigo-200">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <Activity className="h-5 w-5 text-indigo-600" />
                      <span className="text-sm font-semibold text-indigo-700">Días Alquilado</span>
                    </div>
                    <span className="text-3xl font-black text-indigo-800">
                      {selectedItemForProfit?.days_used || 0}
                    </span>
                  </div>
                </div>
              </div>
              
              {/* ========== RENTAL HISTORY TABLE ========== */}
              {itemProfitData.rental_history && itemProfitData.rental_history.length > 0 && (
                <div className="border-2 rounded-xl overflow-hidden">
                  <div className="bg-slate-800 px-4 py-3 text-sm font-bold text-white uppercase tracking-wide flex items-center gap-2">
                    <Calendar className="h-4 w-4" />
                    Historial de Alquileres (Últimos 10)
                  </div>
                  <div className="max-h-48 overflow-y-auto">
                    <table className="w-full">
                      <thead className="bg-slate-100 sticky top-0">
                        <tr>
                          <th className="px-4 py-2 text-left text-xs font-semibold text-slate-600">Fecha</th>
                          <th className="px-4 py-2 text-left text-xs font-semibold text-slate-600">Cliente</th>
                          <th className="px-4 py-2 text-center text-xs font-semibold text-slate-600">Días</th>
                          <th className="px-4 py-2 text-right text-xs font-semibold text-slate-600">Ingreso</th>
                        </tr>
                      </thead>
                      <tbody>
                        {itemProfitData.rental_history.map((rental, idx) => (
                          <tr key={idx} className="border-t hover:bg-slate-50">
                            <td className="px-4 py-2 text-sm text-slate-600">{rental.date || '-'}</td>
                            <td className="px-4 py-2 text-sm font-medium text-slate-800">{rental.customer || '-'}</td>
                            <td className="px-4 py-2 text-sm text-center text-slate-600">{rental.days || '-'}</td>
                            <td className="px-4 py-2 text-sm text-right font-bold text-emerald-600">
                              +€{(rental.revenue || 0).toFixed(2)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="py-12 text-center">
              <XCircle className="h-12 w-12 text-red-400 mx-auto mb-4" />
              <p className="text-slate-500">No se pudieron cargar los datos de rentabilidad</p>
            </div>
          )}
          
          <DialogFooter className="gap-2">
            <Button variant="outline" onClick={() => setShowProfitModal(false)}>
              Cerrar
            </Button>
            {selectedItemForProfit && (
              <Button onClick={() => {
                setShowProfitModal(false);
                openEditDialog(selectedItemForProfit);
              }} className="bg-emerald-600 hover:bg-emerald-700">
                <Edit2 className="h-4 w-4 mr-2" />
                Editar Producto
              </Button>
            )}
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <PlanLimitModal
        open={planLimitModal.open}
        onClose={() => setPlanLimitModal(prev => ({ ...prev, open: false }))}
        limitType={planLimitModal.limitType}
        currentCount={planLimitModal.currentCount}
        maxCount={planLimitModal.maxCount}
        planType={planLimitModal.planType}
      />
    </div>
  );
}
