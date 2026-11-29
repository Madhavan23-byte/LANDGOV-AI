import { describe, it, expect, vi } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import React from 'react';
import { Navbar } from '../components/layout/Navbar';
import { AuthProvider } from '../context/AuthContext';

// Mock health check
vi.mock('../services/api', () => ({
  api: {
    checkDatabaseHealth: vi.fn().mockResolvedValue({ status: 'healthy', database: 'connected' }),
    setUserId: vi.fn(),
    login: vi.fn().mockResolvedValue({ access_token: 'mock-jwt-token' }),
  },
}));

describe('Navbar Component', () => {
  it('renders branding and institutional role switcher', async () => {
    render(
      <AuthProvider>
        <Navbar />
      </AuthProvider>
    );

    expect(screen.getByText('LandGov AI')).toBeInTheDocument();
    expect(screen.getByText('Module 1 • v1.0')).toBeInTheDocument();

    // Default admin role button
    const userButton = screen.getByLabelText(/User account and role selector/i);
    expect(userButton).toBeInTheDocument();
    expect(screen.getByText('ADMIN')).toBeInTheDocument();

    // Open user menu
    fireEvent.click(userButton);
    expect(screen.getByText(/Institutional Role Switcher/i)).toBeInTheDocument();
    expect(screen.getByText('REVENUE OFFICER')).toBeInTheDocument();
    expect(screen.getByText('REVIEWER')).toBeInTheDocument();
    expect(screen.getByText('AUDITOR')).toBeInTheDocument();

    // Switch to Auditor
    fireEvent.click(screen.getByText('K. Anjali (State Land Auditor)'));
    expect(screen.getByText('AUDITOR')).toBeInTheDocument();
  });
});
