import type { ReactNode } from "react";
import { Link, NavLink } from "react-router-dom";
import logo from "../assets/logo.svg";
import type { Jurisdiction } from "../types/api";
import { JURISDICTIONS } from "../types/api";

interface LayoutProps {
  jurisdiction: Jurisdiction;
  onJurisdictionChange: (jurisdiction: Jurisdiction) => void;
  onSignOut: () => void;
  isAdmin: boolean;
  children: ReactNode;
}

interface NavItem {
  to: string;
  label: string;
  end?: boolean;
}

const NAV_ITEMS: NavItem[] = [
  { to: "/", label: "Ask a question", end: true },
  { to: "/ingredient-check", label: "Ingredient check" },
  { to: "/label-check", label: "Label check" },
  { to: "/nutrition-claims", label: "Nutrition claims" },
];

const ADMIN_NAV_ITEM: NavItem = { to: "/admin/access-requests", label: "Access requests" };

export default function Layout({
  jurisdiction,
  onJurisdictionChange,
  onSignOut,
  isAdmin,
  children,
}: LayoutProps) {
  const navItems = isAdmin ? [...NAV_ITEMS, ADMIN_NAV_ITEM] : NAV_ITEMS;

  return (
    <div className="app-shell">
      <header className="topbar">
        <Link to="/" className="topbar-brand">
          <img
            src={logo}
            alt="Food Computing Academy"
            className="topbar-logo"
          />
          <span className="topbar-title">Regulatory Compliance Assistant</span>
        </Link>
        <div className="topbar-right">
          <div className="jurisdiction-indicator">
            <div className="jurisdiction-selector">
              <label htmlFor="jurisdiction-select">Jurisdiction</label>
              <select
                id="jurisdiction-select"
                value={jurisdiction}
                onChange={(event) =>
                  onJurisdictionChange(event.target.value as Jurisdiction)
                }
              >
                {JURISDICTIONS.map((option) => (
                  <option key={option.code} value={option.code}>
                    {option.label} - {option.region}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <button type="button" className="btn-secondary" onClick={onSignOut}>
            Sign out
          </button>
        </div>
      </header>

      <aside className="sidebar">
        <nav className="sidebar-nav">
          {navItems.map((item) => (
            <NavLink
              key={item.to}
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                isActive ? "sidebar-link active" : "sidebar-link"
              }
            >
              {item.label}
            </NavLink>
          ))}
        </nav>
      </aside>

      <main className="main-content">{children}</main>
    </div>
  );
}
