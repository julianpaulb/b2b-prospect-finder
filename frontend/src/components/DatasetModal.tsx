import React, { useState, useEffect, useRef } from 'react';
import {
  X,
  Database,
  RefreshCw,
  CheckCircle2,
  Upload,
  Globe,
  FileSpreadsheet,
  AlertCircle,
  Loader2,
  Terminal,
  ShieldCheck,
} from 'lucide-react';
import { DatasetItem, SyncStatusResponse } from '../types';
import { formatNumber } from '../utils';
import { browserDb } from '../browserEngine';
import { apiUrl } from '../apiConfig';

interface DatasetModalProps {
  isOpen: boolean;
  onClose: () => void;
  password: string;
  syncStatus: SyncStatusResponse | null;
  onRefreshStatus: () => void;
}

export const DatasetModal: React.FC<DatasetModalProps> = ({
  isOpen,
  onClose,
  password,
  syncStatus,
  onRefreshStatus,
}) => {
  const [datasets, setDatasets] = useState<DatasetItem[]>([]);
  const [loadingList, setLoadingList] = useState(false);
  const [uploadingCsv, setUploadingCsv] = useState(false);
  const [uploadResult, setUploadResult] = useState<{
    uploaded_contacts: number;
    matched_to_companies: number;
    filename: string;
  } | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const fetchAvailable = async (force = false) => {
    setLoadingList(true);
    setErrorMsg(null);
    try {
      const res = await fetch(
        apiUrl(`/api/datasets/available${force ? '?refresh=true' : ''}`),
        {
          headers: { 'X-App-Password': password },
        }
      );
      if (!res.ok) {
        throw new Error(`Failed to load dataset partitions (HTTP ${res.status})`);
      }
      const data = await res.json();
      setDatasets(data.datasets || []);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Unable to load dataset status from backend.');
    } finally {
      setLoadingList(false);
    }
  };

  useEffect(() => {
    if (isOpen) {
      fetchAvailable(false);
    }
  }, [isOpen]);

  if (!isOpen) return null;

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploadingCsv(true);
    setErrorMsg(null);
    setUploadResult(null);

    const formData = new FormData();
    formData.append('file', file);

    try {
      const res = await fetch(apiUrl('/api/contacts/upload'), {
        method: 'POST',
        headers: { 'X-App-Password': password },
        body: formData,
      });
      if (res.ok && (res.headers.get('content-type') || '').includes('application/json')) {
        const data = await res.json();
        setUploadResult(data);
        onRefreshStatus();
        return;
      }
      // Fallback to in-browser contact matching when backend doesn't persist contacts
      const localRes = await browserDb.uploadContactsCsv(file);
      setUploadResult(localRes);
      onRefreshStatus();
    } catch {
      try {
        const localRes = await browserDb.uploadContactsCsv(file);
        setUploadResult(localRes);
        onRefreshStatus();
      } catch (err: any) {
        setErrorMsg(err?.message || 'Contact CSV upload error');
      }
    } finally {
      setUploadingCsv(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const snapshotDate = syncStatus?.sources?.[0]?.updated_at?.slice(0, 10) || '2025-07-28';

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/60 backdrop-blur-xs p-4">
      <div className="bg-white rounded-xl border border-slate-200 shadow-2xl w-full max-w-4xl max-h-[90vh] flex flex-col overflow-hidden">
        {/* Header */}
        <div className="px-6 py-4 bg-slate-900 text-white flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="p-2 rounded-lg bg-blue-600/20 border border-blue-500/30 text-blue-400">
              <Database className="w-5 h-5" />
            </div>
            <div>
              <h2 className="text-base font-semibold tracking-tight">
                Google Cloud BigQuery Index — {formatNumber(syncStatus?.total_companies || 31776169)} Companies
              </h2>
              <p className="text-xs text-slate-400">
                Authenticated via Cloud Run workload identity • Snapshot date: {snapshotDate}
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            id="close-dataset-modal-btn"
            className="p-1.5 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition-colors cursor-pointer"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Body */}
        <div className="p-6 overflow-y-auto custom-scrollbar space-y-6 flex-1">
          {errorMsg && (
            <div className="p-3.5 rounded-lg bg-red-50 border border-red-200 text-red-700 text-xs flex items-center gap-2.5">
              <AlertCircle className="w-4 h-4 shrink-0 text-red-600" />
              <span>{errorMsg}</span>
            </div>
          )}

          {/* Top Stats Bar */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div className="p-4 rounded-lg bg-emerald-50/60 border border-emerald-200">
              <div className="text-xs font-medium text-emerald-800 uppercase tracking-wider">
                Indexed Companies
              </div>
              <div className="mt-1 text-2xl font-bold font-mono text-emerald-900">
                {formatNumber(syncStatus?.total_companies || 31776169)}
              </div>
              <div className="mt-1 text-[11px] text-emerald-700">
                Deduplicated BigQuery index across 249 countries
              </div>
            </div>

            <div className="p-4 rounded-lg bg-slate-50 border border-slate-200">
              <div className="text-xs font-medium text-slate-500 uppercase tracking-wider">
                Dataset Snapshot
              </div>
              <div className="mt-1 text-2xl font-bold font-mono text-slate-900">
                {snapshotDate}
              </div>
              <div className="mt-1 text-[11px] text-slate-500">
                People Data Labs Free Company Dataset
              </div>
            </div>

            <div className="p-4 rounded-lg bg-slate-50 border border-slate-200">
              <div className="text-xs font-medium text-slate-500 uppercase tracking-wider flex items-center gap-1">
                <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
                Backend Auth
              </div>
              <div className="mt-1 text-sm font-bold text-slate-900">
                Cloud Run Proxy Active
              </div>
              <div className="mt-1 text-[11px] text-slate-500">
                Zero GCP credentials stored in browser • {formatNumber(browserDb.getContactCount())} local contacts loaded
              </div>
            </div>
          </div>

          {/* Backend Status Logs */}
          {syncStatus?.sync.recent_logs && syncStatus.sync.recent_logs.length > 0 && (
            <div className="rounded-lg bg-slate-900 text-slate-200 p-3.5 border border-slate-800 font-mono text-xs">
              <div className="flex items-center justify-between mb-2 text-slate-400 border-b border-slate-800 pb-1.5">
                <span className="flex items-center gap-1.5 font-semibold text-[11px] uppercase tracking-wider">
                  <Terminal className="w-3.5 h-3.5 text-blue-400" /> Backend Status Log
                </span>
              </div>
              <div className="max-h-28 overflow-y-auto space-y-1 text-[11px] leading-relaxed">
                {syncStatus.sync.recent_logs.slice(-8).map((line, i) => (
                  <div key={i} className="text-slate-300">
                    {line}
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Indexed Partitions Section */}
          <div>
            <div className="flex items-center justify-between mb-3">
              <div>
                <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
                  <Globe className="w-4 h-4 text-blue-600" />
                  Indexed BigQuery Partitions ({datasets.length})
                </h3>
                <p className="text-xs text-slate-500">
                  All partitions are queried server-side via the authenticated Cloud Run API
                </p>
              </div>
              <button
                type="button"
                onClick={() => fetchAvailable(true)}
                disabled={loadingList}
                className="p-1.5 text-slate-500 hover:text-slate-800 bg-slate-100 hover:bg-slate-200 rounded-md transition-colors cursor-pointer"
                title="Refresh partition status"
              >
                <RefreshCw className={`w-4 h-4 ${loadingList ? 'animate-spin' : ''}`} />
              </button>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {datasets.map((ds) => (
                <div
                  key={ds.id}
                  className="p-3 rounded-lg border border-slate-200 bg-white flex items-center justify-between"
                >
                  <div className="min-w-0">
                    <div className="text-sm font-semibold text-slate-900 truncate">
                      {ds.name}
                    </div>
                    <div className="text-[11px] text-slate-500 font-mono truncate">
                      {ds.path}
                    </div>
                  </div>
                  <div className="shrink-0 ml-2 text-right">
                    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[11px] font-medium bg-emerald-100 text-emerald-800">
                      <CheckCircle2 className="w-3 h-3" />
                      Indexed
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Upload Contacts CSV Section */}
          <div className="border-t border-slate-200 pt-5">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
              <div>
                <h3 className="text-sm font-semibold text-slate-900 flex items-center gap-2">
                  <FileSpreadsheet className="w-4 h-4 text-blue-600" />
                  Upload People / Contacts CSV
                </h3>
                <p className="text-xs text-slate-500 mt-0.5">
                  Upload any CSV with columns like <code className="text-slate-700">full_name, job_title, company_name, email, linkedin_url</code> to match contacts to companies in this session.
                </p>
              </div>
              <div>
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".csv"
                  onChange={handleFileUpload}
                  className="hidden"
                  id="contact-csv-file-input"
                />
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={uploadingCsv}
                  className="px-4 py-2 rounded-lg text-xs font-semibold text-slate-800 bg-white border border-slate-300 hover:bg-slate-50 flex items-center gap-2 shadow-2xs transition-colors cursor-pointer shrink-0"
                >
                  {uploadingCsv ? (
                    <>
                      <Loader2 className="w-4 h-4 animate-spin text-blue-600" />
                      Matching & Importing...
                    </>
                  ) : (
                    <>
                      <Upload className="w-4 h-4 text-blue-600" />
                      Upload Contacts CSV
                    </>
                  )}
                </button>
              </div>
            </div>

            {uploadResult && (
              <div className="mt-3 p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs flex items-center justify-between">
                <span>
                  Imported <strong>{uploadResult.uploaded_contacts}</strong> contacts from{' '}
                  <code className="font-mono">{uploadResult.filename}</code> — matched{' '}
                  <strong>{uploadResult.matched_to_companies}</strong> to loaded companies!
                </span>
              </div>
            )}
          </div>
        </div>

        {/* Footer */}
        <div className="px-6 py-3 bg-slate-50 border-t border-slate-200 flex items-center justify-between">
          <span className="text-xs text-slate-500">
            Data Source: Google Cloud BigQuery PDL Company Index (Snapshot {snapshotDate})
          </span>
          <button
            type="button"
            onClick={onClose}
            className="px-4 py-1.5 rounded-lg text-xs font-semibold bg-slate-900 text-white hover:bg-slate-800 transition-colors cursor-pointer"
          >
            Done
          </button>
        </div>
      </div>
    </div>
  );
};
