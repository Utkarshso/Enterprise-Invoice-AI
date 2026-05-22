import React, { useState, useEffect } from 'react';
import { UploadCloud, CheckCircle2, AlertCircle, FileText, BarChart3, Clock } from 'lucide-react';

const INGESTION_API = import.meta.env.VITE_INGESTION_API_URL || "http://localhost:8000";
const AUDIT_API = import.meta.env.VITE_AUDIT_API_URL || "http://localhost:8001";
const RAG_API = import.meta.env.VITE_RAG_API_URL || "http://localhost:8002";

export default function App() {
  const [activeTab, setActiveTab] = useState('upload');
  const [ragDocument, setRagDocument] = useState(null);

  return (
    <div className="min-h-screen bg-slate-50">
      {/* Navbar */}
      <nav className="bg-blue-700 shadow-md">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="flex justify-between h-16 items-center">
            <div className="flex items-center space-x-3">
              <FileText className="text-white w-8 h-8" />
              <span className="text-white text-xl font-bold tracking-tight">EnterpriseAI Invoice</span>
            </div>
          </div>
        </div>
      </nav>

      {/* Main Layout */}
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-8">
        
        {/* Tab Navigation */}
        <div className="flex space-x-1 bg-white p-1 rounded-xl shadow-sm mb-8 w-fit border border-slate-200">
          <button
            onClick={() => setActiveTab('upload')}
            className={`flex items-center space-x-2 px-6 py-2.5 rounded-lg text-sm font-medium transition-colors ${
              activeTab === 'upload' 
                ? 'bg-blue-50 text-blue-700' 
                : 'text-slate-600 hover:text-slate-900 hover:bg-slate-50'
            }`}
          >
            <UploadCloud className="w-4 h-4" />
            <span>Upload & Process</span>
          </button>
          <button
            onClick={() => setActiveTab('audit')}
            className={`flex items-center space-x-2 px-6 py-2.5 rounded-lg text-sm font-medium transition-colors ${
              activeTab === 'audit' 
                ? 'bg-blue-50 text-blue-700' 
                : 'text-slate-600 hover:text-slate-900 hover:bg-slate-50'
            }`}
          >
            <BarChart3 className="w-4 h-4" />
            <span>AI Audit Reports</span>
          </button>
          <button
            onClick={() => setActiveTab('rag')}
            className={`flex items-center space-x-2 px-6 py-2.5 rounded-lg text-sm font-medium transition-colors ${
              activeTab === 'rag'
                ? 'bg-blue-50 text-blue-700'
                : 'text-slate-600 hover:text-slate-900 hover:bg-slate-50'
            }`}
          >
            <FileText className="w-4 h-4" />
            <span>Ask PDF</span>
          </button>
        </div>

        {/* Tab Content */}
        {activeTab === 'upload' ? (
          <UploadTab onDocumentIndexed={setRagDocument} />
        ) : activeTab === 'audit' ? (
          <AuditTab />
        ) : (
          <RagTab document={ragDocument} />
        )}
        
      </div>
    </div>
  );
}

function UploadTab({ onDocumentIndexed }) {
  const [file, setFile] = useState(null);
  const [previewUrl, setPreviewUrl] = useState("");
  const [status, setStatus] = useState('idle'); // idle, uploading, processing, success, error
  const [progress, setProgress] = useState(0);
  const [result, setResult] = useState(null);
  const [errorMessage, setErrorMessage] = useState("");

  useEffect(() => {
    if (!file) {
      setPreviewUrl("");
      return undefined;
    }

    const nextPreviewUrl = URL.createObjectURL(file);
    setPreviewUrl(nextPreviewUrl);

    return () => URL.revokeObjectURL(nextPreviewUrl);
  }, [file]);

  const handleFileChange = (e) => {
    if (e.target.files && e.target.files.length > 0) {
      setFile(e.target.files[0]);
      setStatus('idle');
      setResult(null);
      setErrorMessage("");
    }
  };

  const processInvoice = async () => {
    if (!file) return;
    
    setStatus('uploading');
    setProgress(10);
    setErrorMessage("");
    
    const formData = new FormData();
    formData.append('file', file);

    try {
      const res = await fetch(`${INGESTION_API}/scan`, {
        method: 'POST',
        body: formData,
      });

      if (!res.ok) {
        throw new Error(`Upload failed: ${res.statusText}`);
      }
      
      const data = await res.json();
      const txnId = data.transaction_id;
      
      setStatus('processing');
      setProgress(40);
      pollStatus(txnId);

    } catch (err) {
      setStatus('error');
      setErrorMessage(err.message);
    }
  };

  const pollStatus = (txnId) => {
    let attempts = 0;
    const maxAttempts = 180; // Increased to ~6 minutes for CPU-based AI extraction!
    
    const interval = setInterval(async () => {
      attempts++;
      try {
        const res = await fetch(`${INGESTION_API}/status/${txnId}`);
        const data = await res.json();
        
        if (data.status === 'COMPLETED') {
          clearInterval(interval);
          setStatus('success');
          setProgress(100);
          setResult(data.result_data);
          indexForRag(data.file_path, data.file_name);
        } else if (data.status === 'FAILED') {
          clearInterval(interval);
          setStatus('error');
          setErrorMessage(data.error_message || "Processing failed internally.");
        } else {
          // Still processing
          setProgress(p => Math.min(p + 2, 90));
        }

      } catch (err) {
        console.error("Polling error", err);
      }

      if (attempts >= maxAttempts && status !== 'success' && status !== 'error') {
        clearInterval(interval);
        setStatus('error');
        setErrorMessage("Timeout: Extraction took too long. Check back later.");
      }
    }, 2000);
  };

  const indexForRag = async (filePath, fileName) => {
    if (!filePath || !onDocumentIndexed) return;
    try {
      const res = await fetch(`${RAG_API}/index-file`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ file_path: filePath, filename: fileName }),
      });
      if (!res.ok) {
        throw new Error(await readErrorMessage(res, 'RAG indexing failed'));
      }
      const data = await res.json();
      onDocumentIndexed({
        documentId: data.document_id,
        filename: data.filename,
        filePath: data.source_file_path,
      });
    } catch (err) {
      setErrorMessage((prev) => prev ? `${prev}\nRAG: ${err.message}` : err.message);
    }
  };

  return (
    <div className="bg-white rounded-2xl shadow-sm border border-slate-200 overflow-hidden">
      <div className="p-8 border-b border-slate-100">
        <h2 className="text-xl font-bold text-slate-800 mb-2">Submit Invoice for Extraction</h2>
        <p className="text-slate-500 text-sm">Upload a PDF or Image. The AI worker will automatically parse structured data.</p>
      </div>
      
      <div className="p-8 grid grid-cols-1 lg:grid-cols-2 gap-12">
        {/* Left Col: Upload */}
        <div>
          <div className="border-2 border-dashed border-slate-300 rounded-xl p-8 flex flex-col items-center justify-center bg-slate-50 hover:bg-blue-50 transition-colors">
            <UploadCloud className="text-blue-500 w-12 h-12 mb-4" />
            <p className="text-sm text-slate-600 mb-4 font-medium">Drag & drop your file here, or browse</p>
            <p className="text-xs text-slate-400 mb-6">Supports .PDF, .PNG, .JPG</p>
            <input 
              type="file" 
              accept=".pdf,.png,.jpg,.jpeg" 
              onChange={handleFileChange} 
              className="block w-full text-sm text-slate-500 file:mr-4 file:py-2 file:px-4 file:rounded-full file:border-0 file:text-sm file:font-semibold file:bg-blue-50 file:text-blue-700 hover:file:bg-blue-100 cursor-pointer"
            />
          </div>

          {file && (
            <div className="mt-6 bg-slate-50 border border-slate-200 rounded-xl p-4">
              <div className="flex items-start justify-between gap-3 mb-3">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-1">Selected File</p>
                  <p className="text-sm font-semibold text-slate-900 break-all">{file.name}</p>
                  <p className="text-xs text-slate-500 mt-1">{Math.max(1, Math.round(file.size / 1024))} KB</p>
                </div>
                <span className="text-[11px] font-semibold uppercase tracking-[0.18em] text-blue-700 bg-blue-50 px-3 py-1 rounded-full border border-blue-100">
                  {status === 'uploading' ? 'Uploading' : status === 'processing' ? 'Processing' : 'Ready'}
                </span>
              </div>

              {previewUrl && file.type === 'application/pdf' ? (
                <iframe
                  title="PDF preview"
                  src={previewUrl}
                  className="w-full h-72 rounded-lg border border-slate-200 bg-white"
                />
              ) : previewUrl ? (
                <img
                  src={previewUrl}
                  alt={file.name}
                  className="w-full max-h-72 object-contain rounded-lg border border-slate-200 bg-white"
                />
              ) : null}
            </div>
          )}

          <button 
            onClick={processInvoice}
            disabled={!file || status === 'uploading' || status === 'processing'}
            className="mt-6 w-full bg-blue-600 hover:bg-blue-700 text-white font-semibold py-3 px-4 rounded-xl shadow-sm transition-all disabled:opacity-50 disabled:cursor-not-allowed flex justify-center items-center"
          >
            {status === 'uploading' ? 'Uploading...' : status === 'processing' ? 'Extracting via AI...' : 'Process Invoice'}
          </button>

          {/* Progress / Status feedback */}
          {status !== 'idle' && status !== 'error' && status !== 'success' && (
            <div className="mt-6">
              <div className="flex justify-between text-xs font-semibold text-blue-600 mb-2">
                <span className="flex items-center"><Clock className="w-3 h-3 mr-1 animate-spin" /> Processing</span>
                <span>{progress}%</span>
              </div>
              <div className="w-full bg-slate-100 rounded-full h-2 overflow-hidden">
                <div className="bg-blue-600 h-2 rounded-full transition-all duration-300 ease-out" style={{ width: `${progress}%` }}></div>
              </div>
            </div>
          )}

          {status === 'error' && (
            <div className="mt-6 p-4 bg-red-50 text-red-700 rounded-xl flex items-start border border-red-100">
              <AlertCircle className="w-5 h-5 mr-3 shrink-0 mt-0.5" />
              <p className="text-sm font-medium">{errorMessage}</p>
            </div>
          )}
        </div>

        {/* Right Col: Results */}
        <div>
          {status === 'success' && result ? (
            <div className="animate-in fade-in slide-in-from-bottom-4 duration-500">
              <div className="flex items-center space-x-3 mb-6">
                <div className="w-10 h-10 bg-green-100 rounded-full flex items-center justify-center">
                  <CheckCircle2 className="text-green-600 w-6 h-6" />
                </div>
                <h3 className="text-lg font-bold text-slate-800">Extraction Complete</h3>
              </div>

              <div className="bg-slate-50 border border-slate-100 rounded-2xl p-5 mb-6">
                <div className="flex items-center justify-between mb-4">
                  <h4 className="text-sm font-bold text-slate-700 uppercase tracking-wider">Invoice Summary</h4>
                  <span className="text-xs font-medium text-blue-700 bg-blue-50 px-3 py-1 rounded-full border border-blue-100">
                    {result.currency || 'USD'}
                  </span>
                </div>
                <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                  <SummaryField label="Invoice No" value={result.invoice_number} />
                  <SummaryField label="Invoice Date" value={result.invoice_date} />
                  <SummaryField label="Vendor" value={result.vendor_name} span={2} />
                  <SummaryField label="GST Number" value={result.gst_number} />
                  <SummaryField label="PO Number" value={result.po_number} />
                  <SummaryField label="Tax Amount" value={formatCurrency(result.tax_amount, result.currency)} />
                  <SummaryField label="Total Amount" value={formatCurrency(result.total_amount, result.currency)} highlight />
                </div>
              </div>

              {Array.isArray(result.line_items) && result.line_items.length > 0 && (
                <div className="bg-white border border-slate-200 rounded-2xl overflow-hidden shadow-sm">
                  <div className="px-5 py-4 border-b border-slate-100 bg-slate-50">
                    <h4 className="text-sm font-bold text-slate-700 uppercase tracking-wider">Line Items</h4>
                  </div>
                  <div className="divide-y divide-slate-100">
                    {result.line_items.map((item, index) => (
                      <div key={index} className="p-5 grid grid-cols-1 md:grid-cols-4 gap-3">
                        <SummaryField label="Description" value={item.description} span={2} />
                        <SummaryField label="Qty" value={item.quantity} />
                        <SummaryField label="Unit Price" value={formatCurrency(item.unit_price, result.currency)} />
                        <SummaryField label="Line Total" value={formatCurrency(item.total, result.currency)} highlight />
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div className="h-full border-2 border-dashed border-slate-100 rounded-xl flex items-center justify-center p-8 bg-slate-50/50">
              <div className="text-center">
                <FileText className="w-12 h-12 text-slate-300 mx-auto mb-3" />
                <p className="text-slate-400 text-sm">Extracted data will appear here</p>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function SummaryField({ label, value, highlight = false, span = 1 }) {
  const displayValue = value === null || value === undefined || value === '' ? 'N/A' : value;
  return (
    <div className={`rounded-xl border px-4 py-3 ${highlight ? 'bg-blue-50 border-blue-100' : 'bg-white border-slate-200'} ${span === 2 ? 'md:col-span-2' : ''}`}>
      <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-500 mb-1">{label}</p>
      <p className={`text-sm font-semibold break-words ${highlight ? 'text-blue-800' : 'text-slate-900'}`}>
        {displayValue}
      </p>
    </div>
  );
}

function formatCurrency(value, currency) {
  if (value === null || value === undefined || value === '') {
    return 'N/A';
  }

  const numericValue = Number(value);
  if (Number.isNaN(numericValue)) {
    return value;
  }

  return `${currency || 'USD'} ${numericValue.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function AuditTab() {
  const [days, setDays] = useState(7);
  const [loading, setLoading] = useState(false);
  const [report, setReport] = useState(null);
  const [error, setError] = useState("");

  const generateReport = async () => {
    setLoading(true);
    setError("");
    try {
      const res = await fetch(`${AUDIT_API}/generate-report?days=${days}`);
      if(!res.ok) throw new Error("Failed to fetch report");
      const data = await res.json();
      setReport(data);
    } catch(err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="bg-white rounded-2xl shadow-sm border border-slate-200 overflow-hidden">
      <div className="p-8 border-b border-slate-100 flex flex-col md:flex-row md:items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-bold text-slate-800 mb-2">Audit & Analytics</h2>
          <p className="text-slate-500 text-sm">Pull on-demand aggregates from the AI Auditor service.</p>
        </div>
        <div className="flex items-center space-x-4 bg-slate-50 p-2 rounded-xl border border-slate-100">
          <label className="text-sm font-semibold text-slate-600 ml-2">Time Window:</label>
          <select 
            value={days} 
            onChange={(e) => setDays(Number(e.target.value))}
            className="bg-white border border-slate-300 text-slate-900 text-sm rounded-lg focus:ring-blue-500 focus:border-blue-500 block p-2.5 font-medium outline-none"
          >
            <option value={1}>Last 24 Hours</option>
            <option value={7}>Last 7 Days</option>
            <option value={30}>Last 30 Days</option>
          </select>
          <button 
            onClick={generateReport}
            disabled={loading}
            className="bg-blue-600 hover:bg-blue-700 text-white font-semibold py-2.5 px-6 rounded-lg shadow-sm transition-colors text-sm disabled:opacity-50"
          >
            {loading ? 'Fetching...' : 'Generate'}
          </button>
        </div>
      </div>

      <div className="p-8">
        {error && (
          <div className="mb-6 p-4 bg-red-50 text-red-700 rounded-xl flex items-start border border-red-100">
            <AlertCircle className="w-5 h-5 mr-3 shrink-0 mt-0.5" />
            <p className="text-sm font-medium">{error}</p>
          </div>
        )}

        {report && report.status === 'success' && (
          <div className="animate-in fade-in duration-500">
            
            {/* KPI Cards */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6 mb-8">
              <div className="bg-white border border-slate-200 p-6 rounded-2xl shadow-sm flex items-center space-x-4">
                <div className="p-4 bg-blue-50 rounded-xl">
                  <FileText className="w-8 h-8 text-blue-600" />
                </div>
                <div>
                  <p className="text-sm text-slate-500 font-semibold uppercase tracking-wider mb-1">Total Processed</p>
                  <p className="text-3xl font-bold text-slate-900">{report.summary.total_invoices}</p>
                </div>
              </div>
              
              <div className="bg-white border border-slate-200 p-6 rounded-2xl shadow-sm flex items-center space-x-4">
                <div className="p-4 bg-emerald-50 rounded-xl">
                  <BarChart3 className="w-8 h-8 text-emerald-600" />
                </div>
                <div>
                  <p className="text-sm text-slate-500 font-semibold uppercase tracking-wider mb-1">Total Audited Spend</p>
                  <p className="text-3xl font-bold text-slate-900">
                    <span className="text-lg text-slate-400 mr-1">$</span>
                    {report.summary.total_spend.toLocaleString(undefined, {minimumFractionDigits: 2})}
                  </p>
                </div>
              </div>
            </div>

            {/* Table */}
            <div className="border border-slate-200 rounded-2xl overflow-hidden shadow-sm">
              <table className="min-w-full divide-y border-collapse divide-slate-200">
                <thead className="bg-slate-50">
                  <tr>
                    <th scope="col" className="px-6 py-4 text-left text-xs font-bold text-slate-500 uppercase tracking-wider">Invoice / File</th>
                    <th scope="col" className="px-6 py-4 text-left text-xs font-bold text-slate-500 uppercase tracking-wider">Vendor</th>
                    <th scope="col" className="px-6 py-4 text-left text-xs font-bold text-slate-500 uppercase tracking-wider">Processed Date</th>
                    <th scope="col" className="px-6 py-4 text-right text-xs font-bold text-slate-500 uppercase tracking-wider">Amount</th>
                  </tr>
                </thead>
                <tbody className="bg-white divide-y divide-slate-100">
                  {report.details && report.details.length > 0 ? (
                    report.details.map((item, idx) => (
                      <tr key={idx} className="hover:bg-slate-50 transition-colors">
                        <td className="px-6 py-4 whitespace-nowrap">
                          <div className="text-sm font-semibold text-slate-900">{item.invoice_number || 'UNKNOWN'}</div>
                          <div className="text-xs text-slate-500">{item.file_name}</div>
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap">
                          <div className="text-sm text-slate-700 font-medium">{item.vendor_name || '--'}</div>
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap">
                          <div className="text-sm text-slate-500">
                            {new Date(item.processed_date).toLocaleString()}
                          </div>
                        </td>
                        <td className="px-6 py-4 whitespace-nowrap text-right">
                          <div className="text-sm font-bold text-slate-900">
                            ${(item.total_amount || 0).toLocaleString(undefined, {minimumFractionDigits: 2})}
                          </div>
                        </td>
                      </tr>
                    ))
                  ) : (
                    <tr>
                      <td colSpan="4" className="px-6 py-8 text-center text-slate-500 font-medium">
                        No invoices found for this period.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

          </div>
        )}

      </div>
    </div>
  );
}

function RagTab({ document }) {
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [answer, setAnswer] = useState(null);
  const [sources, setSources] = useState([]);
  const [error, setError] = useState("");

  const readErrorMessage = async (res, fallbackPrefix) => {
    try {
      const data = await res.json();
      return `${fallbackPrefix}: ${data.detail || data.message || res.statusText}`;
    } catch {
      try {
        const text = await res.text();
        return `${fallbackPrefix}: ${text || res.statusText}`;
      } catch {
        return `${fallbackPrefix}: ${res.statusText}`;
      }
    }
  };

  const askPdf = async () => {
    if (!document?.documentId || !question.trim()) return;
    setAsking(true);
    setError("");
    setAnswer(null);
    setSources([]);
    try {
      const res = await fetch(`${RAG_API}/ask`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ document_id: document.documentId, question }),
      });
      if (!res.ok) {
        throw new Error(await readErrorMessage(res, 'Question failed'));
      }
      const data = await res.json();
      setAnswer(data.answer);
      setSources(data.sources || []);
    } catch (err) {
      setError(err.message);
    } finally {
      setAsking(false);
    }
  };

  return (
    <div className="bg-white rounded-2xl shadow-sm border border-slate-200 overflow-hidden">
      <div className="p-8 border-b border-slate-100">
        <h2 className="text-xl font-bold text-slate-800 mb-2">Ask PDF with Gemini</h2>
        <p className="text-slate-500 text-sm">Use the same PDF you uploaded for OCR extraction. Gemini answers from that indexed document.</p>
      </div>

      <div className="p-8 grid grid-cols-1 lg:grid-cols-2 gap-12">
        <div>
          <div className="bg-slate-50 border border-slate-200 rounded-xl p-5">
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-1">Indexed PDF</p>
            <p className="text-sm text-slate-800 break-all">
              {document?.filename || 'No OCR-uploaded PDF indexed yet'}
            </p>
            <p className="text-xs text-slate-500 mt-3 break-all">
              {document?.filePath || 'Upload a PDF in the OCR tab first. The same file will be used here.'}
            </p>
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-500 mt-4 mb-1">Document ID</p>
            <p className="text-sm text-slate-800 break-all">{document?.documentId || 'Waiting for OCR upload...'}</p>
          </div>

          {error && (
            <div className="mt-6 p-4 bg-red-50 text-red-700 rounded-xl flex items-start border border-red-100">
              <AlertCircle className="w-5 h-5 mr-3 shrink-0 mt-0.5" />
              <p className="text-sm font-medium">{error}</p>
            </div>
          )}
        </div>

        <div>
          <div className="bg-white border border-slate-200 rounded-2xl p-5 shadow-sm">
            <p className="text-sm font-semibold text-slate-700 mb-3">Ask a question about the PDF</p>
            <textarea
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              rows={5}
              placeholder="For example: What is the invoice total? Who is the vendor?"
              className="w-full border border-slate-300 rounded-xl p-4 text-sm text-slate-900 focus:outline-none focus:ring-2 focus:ring-blue-500 focus:border-blue-500 resize-none"
            />
            <button
              onClick={askPdf}
              disabled={!document?.documentId || !question.trim() || asking}
              className="mt-4 w-full bg-blue-600 hover:bg-blue-700 text-white font-semibold py-3 px-4 rounded-xl shadow-sm transition-all disabled:opacity-50 disabled:cursor-not-allowed"
            >
              {asking ? 'Thinking...' : 'Ask Gemini'}
            </button>
          </div>

          {answer && (
            <div className="mt-6 bg-blue-50 border border-blue-100 rounded-2xl p-5">
              <p className="text-sm font-semibold uppercase tracking-wider text-blue-700 mb-2">Answer</p>
              <p className="text-slate-900 text-sm leading-6">{answer}</p>
            </div>
          )}

          {sources.length > 0 && (
            <div className="mt-6 bg-white border border-slate-200 rounded-2xl overflow-hidden shadow-sm">
              <div className="px-5 py-4 border-b border-slate-100 bg-slate-50">
                <h4 className="text-sm font-bold text-slate-700 uppercase tracking-wider">Sources</h4>
              </div>
              <div className="divide-y divide-slate-100">
                {sources.map((source, index) => (
                  <div key={index} className="p-5">
                    <p className="text-xs font-semibold text-slate-500 mb-1">Page {source.page} · Chunk {source.chunk_index}</p>
                    <p className="text-sm text-slate-800 leading-6">{source.snippet}</p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
