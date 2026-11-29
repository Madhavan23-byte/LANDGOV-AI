import { describe, it, expect } from 'vitest';
import { render, screen } from '@testing-library/react';
import React from 'react';
import { LegalBanner } from '../components/layout/LegalBanner';

describe('LegalBanner Component', () => {
  it('renders statutory disclaimer warning clearly', () => {
    render(<LegalBanner />);
    expect(screen.getByRole('note')).toBeInTheDocument();
    expect(screen.getByText(/Statutory Disclaimer:/i)).toBeInTheDocument();
    expect(
      screen.getByText(/Verification within LandGov AI denotes internal human review/i)
    ).toBeInTheDocument();
    expect(
      screen.getByText((content) => content.includes('constitute judicial certification of ownership'))
    ).toBeInTheDocument();
  });
});
