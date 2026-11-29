import React, { useRef, useState } from 'react';
import { useAuth } from '../../context/AuthContext';
import { api } from '../../services/api';
import { Document, DocumentType } from '../../types/api';
import {
  UploadCloud,
  FileCheck,
  AlertCircle,
  CheckCircle2,
  Lock,
  ArrowRight,
  ShieldCheck,
} from 'lucide-react';

const ALLOWED_EXTENSIONS = ['.pdf', '.tiff', '.tif', '.png', '.jpg', '.jpeg'];
const MAX_SIZE_MB = 50;

interface UploadZoneProps {
  onUploadSuccess: (doc: Document) => void;
}

export const UploadZone: React.FC<UploadZoneProps> = ({ onUploadSuccess }) => {
  const { canUpload, currentUser } = useAuth();
  const fileInputRef = useRef<HTMLInputElement>(null);

  const [dragActive, setDragActive] = useState(false);
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [documentType, setDocumentType] = useState<DocumentType>('PATTA_CHITTA');
  const [fileNumber, setFileNumber] = useState('');
  const [uploading, setUploading] = useState(false);
  const [progress, setProgress] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [successDoc, setSuccessDoc] = useState<Document | null>(null);

  const handleDrag = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    if (e.type === 'dragenter' || e.type === 'dragover') {
      setDragActive(true);
    } else if (e.type === 'dragleave') {
      setDragActive(false);
    }
  };

  const validateAndSetFile = (file: File) => {
    setError(null);
    const ext = '.' + file.name.split('.').pop()?.toLowerCase();
    if (!ALLOWED_EXTENSIONS.includes(ext)) {
      setError(`Invalid format: ${ext}. Allowed formats are PDF, TIFF, PNG, and JPEG.`);
      return;
    }
    if (file.size > MAX_SIZE_MB * 1024 * 1024) {
      setError(`File exceeds maximum permissible size of ${MAX_SIZE_MB} MB (${(file.size / (1024 * 1024)).toFixed(1)} MB).`);
      return;
    }
    setSelectedFile(file);
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    e.stopPropagation();
    setDragActive(false);
    if (e.dataTransfer.files && e.dataTransfer.files[0]) {
      validateAndSetFile(e.dataTransfer.files[0]);
    }
  };

  const handleFileInput = (e: React.ChangeEvent<HTMLInputElement>) => {
    if (e.target.files && e.target.files[0]) {
      validateAndSetFile(e.target.files[0]);
    }
  };

  const handleUploadSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedFile) return;

    setUploading(true);
    setProgress(25);
    setError(null);

    const formData = new FormData();
    formData.append('file', selectedFile);
    formData.append('document_type', documentType);
    if (fileNumber.trim()) {
      formData.append('file_number', fileNumber.trim());
    }

    try {
      setProgress(60);
      const doc = await api.uploadDocument(formData);
      setProgress(100);
      setSuccessDoc(doc);
      setSelectedFile(null);
      setFileNumber('');
      onUploadSuccess(doc);
    } catch (err: any) {
      setError(err.message || 'Upload failed. Check format or database connectivity.');
    } finally {
      setUploading(false);
    }
  };

  if (!canUpload) {
    return (
      <div className="bg-amber-50 border border-amber-200 rounded-xl p-6 text-center max-w-xl mx-auto my-8">
        <Lock className="w-10 h-10 text-amber-600 mx-auto mb-3" />
        <h2 className="text-base font-bold text-amber-900">Upload Restricted by Policy</h2>
        <p className="text-xs text-amber-800 mt-2 leading-relaxed">
          Your current account role (<strong>{currentUser.role}</strong>) does not have ingestion privileges.
          Only <strong>ADMIN</strong> and <strong>REVENUE_OFFICER</strong> roles are permitted to ingest new
          documents into the permanent repository. Use the role switcher in the header to switch to an authorized profile.
        </p>
      </div>
    );
  }

  return (
    <div className="max-w-3xl mx-auto space-y-6">
      <div className="border-b border-slate-200 pb-4">
        <h1 className="text-xl font-bold text-slate-900 tracking-tight">Ingest Land Record Document</h1>
        <p className="text-xs text-slate-500 mt-1">
          Secure, bit-preserved archival upload with cryptographic SHA-256 fingerprinting.
        </p>
      </div>

      {successDoc && (
        <div className="p-5 bg-emerald-50 border border-emerald-200 rounded-xl space-y-3">
          <div className="flex items-center gap-2.5 text-emerald-900 font-semibold text-sm">
            <CheckCircle2 className="w-5 h-5 text-emerald-600" />
            Document Ingested and Cryptographically Anchored
          </div>
          <div className="text-xs text-emerald-800 space-y-1 font-mono bg-white p-3 rounded-lg border border-emerald-100">
            <div><strong>Document ID:</strong> {successDoc.id}</div>
            <div><strong>Original Name:</strong> {successDoc.original_filename}</div>
            <div><strong>SHA-256:</strong> {successDoc.sha256_hash}</div>
            <div><strong>Status:</strong> {successDoc.processing_status}</div>
          </div>
          <div className="flex justify-end gap-2 pt-1">
            <button
              onClick={() => setSuccessDoc(null)}
              className="text-xs px-3 py-1.5 border border-emerald-300 rounded-lg text-emerald-800 hover:bg-emerald-100 transition"
            >
              Upload Another
            </button>
            <button
              onClick={() => onUploadSuccess(successDoc)}
              className="text-xs px-3 py-1.5 bg-emerald-700 text-white font-semibold rounded-lg hover:bg-emerald-800 transition flex items-center gap-1"
            >
              View Document Details <ArrowRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      )}

      {error && (
        <div className="p-4 bg-rose-50 border border-rose-200 rounded-xl text-rose-800 text-xs flex items-center gap-2">
          <AlertCircle className="w-4 h-4 text-rose-600 flex-shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <form onSubmit={handleUploadSubmit} className="space-y-5 bg-white p-6 rounded-xl border border-slate-200 shadow-sm">
        {/* Drag and drop target */}
        <div
          onDragEnter={handleDrag}
          onDragLeave={handleDrag}
          onDragOver={handleDrag}
          onDrop={handleDrop}
          onClick={() => fileInputRef.current?.click()}
          className={`border-2 border-dashed rounded-xl p-8 text-center cursor-pointer transition ${
            dragActive
              ? 'border-emerald-500 bg-emerald-50/50'
              : selectedFile
              ? 'border-slate-400 bg-slate-50'
              : 'border-slate-300 hover:border-slate-400 bg-slate-50/50'
          }`}
        >
          <input
            ref={fileInputRef}
            type="file"
            onChange={handleFileInput}
            accept=".pdf,.tiff,.tif,.png,.jpg,.jpeg"
            className="hidden"
          />

          {selectedFile ? (
            <div className="flex flex-col items-center gap-2">
              <FileCheck className="w-10 h-10 text-emerald-600" />
              <div className="text-sm font-semibold text-slate-800">{selectedFile.name}</div>
              <div className="text-xs text-slate-500">
                {(selectedFile.size / (1024 * 1024)).toFixed(2)} MB • Ready for ingestion
              </div>
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  setSelectedFile(null);
                }}
                className="mt-2 text-xs text-rose-600 hover:underline"
              >
                Choose another file
              </button>
            </div>
          ) : (
            <div className="flex flex-col items-center gap-2">
              <UploadCloud className="w-10 h-10 text-slate-400" />
              <div className="text-sm font-medium text-slate-700">
                Drag & drop original land record scan, or <span className="text-emerald-600 underline font-semibold">browse files</span>
              </div>
              <div className="text-xs text-slate-400">
                Supports PDF, TIFF, PNG, and JPEG up to 50 MB
              </div>
            </div>
          )}
        </div>

        {/* Metadata Inputs */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Document Classification Type
            </label>
            <select
              value={documentType}
              onChange={(e) => setDocumentType(e.target.value as DocumentType)}
              className="w-full text-xs px-3 py-2 border border-slate-300 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-emerald-500"
            >
              <option value="PATTA_CHITTA">Patta Chitta (பட்டா சிட்டா)</option>
              <option value="SETTLEMENT_REGISTER">Settlement Register (செட்டில்மென்ட் பதிவேடு)</option>
              <option value="FMB_SKETCH">FMB Sketch (புல வரைபடம்)</option>
              <option value="KHASRA">Khasra / Khatauni (खसरा / खतौनी)</option>
              <option value="ACQUISITION_GAZETTE_SEC11">Acquisition Gazette Sec 11</option>
              <option value="UNCLASSIFIED">Unclassified Revenue Record</option>
            </select>
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700 mb-1">
              Official File Number (Optional)
            </label>
            <input
              type="text"
              value={fileNumber}
              onChange={(e) => setFileNumber(e.target.value)}
              placeholder="e.g. TN-REV-2023-0091"
              className="w-full text-xs px-3 py-2 border border-slate-300 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-emerald-500"
            />
          </div>
        </div>

        {/* Progress Bar */}
        {uploading && (
          <div className="space-y-1.5">
            <div className="flex justify-between text-xs text-slate-600 font-medium">
              <span>Streaming bytes & calculating SHA-256...</span>
              <span>{progress}%</span>
            </div>
            <div className="w-full h-2 bg-slate-100 rounded-full overflow-hidden">
              <div
                className="h-full bg-emerald-500 transition-all duration-300 rounded-full"
                style={{ width: `${progress}%` }}
              />
            </div>
          </div>
        )}

        {/* Security & Action Footer */}
        <div className="pt-2 border-t border-slate-100 flex flex-col sm:flex-row items-center justify-between gap-3 text-xs text-slate-500">
          <div className="flex items-center gap-1.5 text-slate-500">
            <ShieldCheck className="w-4 h-4 text-emerald-600" />
            <span>Files are preserved bit-identical with immutable audit trail.</span>
          </div>
          <button
            type="submit"
            disabled={!selectedFile || uploading}
            className={`w-full sm:w-auto px-5 py-2 rounded-lg font-semibold text-white text-xs transition ${
              !selectedFile || uploading
                ? 'bg-slate-300 cursor-not-allowed'
                : 'bg-slate-900 hover:bg-slate-800 shadow-sm'
            }`}
          >
            {uploading ? 'Processing Ingestion...' : 'Ingest and Preserve'}
          </button>
        </div>
      </form>
    </div>
  );
};
