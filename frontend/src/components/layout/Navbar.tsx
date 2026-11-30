import React, { useEffect, useState } from 'react';
import { useAuth } from '../../context/AuthContext';
import { api } from '../../services/api';
import { Shield, Database, UserCheck, ChevronDown } from 'lucide-react';
import { UserRole } from '../../types/api';

const roleBadgeColors: Record<UserRole, string> = {
  ADMIN: 'bg-purple-100 text-purple-800 border-purple-300',
  SUPERVISOR: 'bg-indigo-100 text-indigo-800 border-indigo-300',
  REVENUE_OFFICER: 'bg-blue-100 text-blue-800 border-blue-300',
  OFFICER: 'bg-sky-100 text-sky-800 border-sky-300',
  REVIEWER: 'bg-emerald-100 text-emerald-800 border-emerald-300',
  VIEWER: 'bg-slate-100 text-slate-700 border-slate-300',
  AUDITOR: 'bg-amber-100 text-amber-800 border-amber-300',
};

export const Navbar: React.FC = () => {
  const { currentUser, switchUser, availableUsers } = useAuth();
  const [dbStatus, setDbStatus] = useState<'connected' | 'checking' | 'failed'>('checking');
  const [showUserMenu, setShowUserMenu] = useState(false);

  useEffect(() => {
    let isMounted = true;
    api
      .checkDatabaseHealth()
      .then((res) => {
        if (isMounted) setDbStatus(res.status === 'healthy' ? 'connected' : 'failed');
      })
      .catch(() => {
        if (isMounted) setDbStatus('failed');
      });

    const interval = setInterval(() => {
      api
        .checkDatabaseHealth()
        .then((res) => {
          if (isMounted) setDbStatus(res.status === 'healthy' ? 'connected' : 'failed');
        })
        .catch(() => {
          if (isMounted) setDbStatus('failed');
        });
    }, 30000);

    return () => {
      isMounted = false;
      clearInterval(interval);
    };
  }, []);

  return (
    <header className="bg-slate-900 text-white shadow-md border-b border-slate-800 sticky top-0 z-40">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
        {/* Emblem & Branding */}
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-lg bg-emerald-600 flex items-center justify-center shadow-inner">
            <Shield className="w-6 h-6 text-white" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="font-bold text-lg tracking-tight">LandGov AI</span>
              <span className="text-xs bg-slate-800 text-emerald-400 font-mono px-2 py-0.5 rounded border border-emerald-900">
                Module 1 • v1.0
              </span>
            </div>
            <p className="text-xs text-slate-400 hidden sm:block">
              Integrated Land Record Digitization & Preservation System
            </p>
          </div>
        </div>

        {/* Database Health & Role Selector */}
        <div className="flex items-center gap-4">
          {/* Database Health Pill */}
          <div
            className="flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium bg-slate-800 border border-slate-700"
            title="PostgreSQL 16 Connection Status"
          >
            <Database className="w-3.5 h-3.5 text-slate-400" />
            <span
              className={`w-2 h-2 rounded-full ${
                dbStatus === 'connected'
                  ? 'bg-emerald-500 animate-pulse'
                  : dbStatus === 'checking'
                  ? 'bg-amber-400'
                  : 'bg-rose-500'
              }`}
            />
            <span className="text-slate-300 capitalize">{dbStatus}</span>
          </div>

          {/* User & Role Switcher */}
          <div className="relative">
            <button
              onClick={() => setShowUserMenu(!showUserMenu)}
              className="flex items-center gap-2.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 border border-slate-700 transition text-left text-sm"
              aria-expanded={showUserMenu}
              aria-label="User account and role selector"
            >
              <UserCheck className="w-4 h-4 text-slate-300" />
              <div className="hidden md:block">
                <div className="font-medium text-xs leading-none text-slate-200">{currentUser.full_name}</div>
                <div className="text-[10px] text-slate-400 mt-0.5">{currentUser.department}</div>
              </div>
              <span
                className={`text-[10px] font-semibold uppercase px-2 py-0.5 rounded border ${
                  roleBadgeColors[currentUser.role]
                }`}
              >
                {currentUser.role.replace('_', ' ')}
              </span>
              <ChevronDown className="w-3.5 h-3.5 text-slate-400 ml-1" />
            </button>

            {showUserMenu && (
              <div className="absolute right-0 mt-2 w-80 bg-white rounded-xl shadow-2xl border border-slate-200 py-2 z-50 text-slate-800 animate-in fade-in slide-in-from-top-2">
                <div className="px-4 py-2 border-b border-slate-100">
                  <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
                    Institutional Role Switcher
                  </p>
                  <p className="text-xs text-slate-500 mt-0.5">
                    Select an official actor profile to verify role-based permissions and audit logs.
                  </p>
                </div>
                <div className="py-1">
                  {availableUsers.map((u) => (
                    <button
                      key={u.id}
                      onClick={() => {
                        switchUser(u);
                        setShowUserMenu(false);
                      }}
                      className={`w-full px-4 py-2.5 text-left flex items-start justify-between hover:bg-slate-50 transition ${
                        u.id === currentUser.id ? 'bg-slate-100 font-semibold' : ''
                      }`}
                    >
                      <div>
                        <div className="text-sm font-medium text-slate-900">{u.full_name}</div>
                        <div className="text-xs text-slate-500">{u.department}</div>
                      </div>
                      <span
                        className={`text-[10px] font-semibold uppercase px-2 py-0.5 rounded border self-center ${
                          roleBadgeColors[u.role]
                        }`}
                      >
                        {u.role.replace('_', ' ')}
                      </span>
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </header>
  );
};
