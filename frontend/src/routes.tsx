import { useEffect } from 'react'
import { Navigate, useRouteError, type RouteObject } from 'react-router'

import { CustomerLayout } from './components/CustomerLayout'
import { Loading } from './components/ui'
import {
  ForgotPasswordPage,
  JoinPage,
  OwnershipAcceptPage,
  OwnershipConfirmPage,
  RegisterConfirmPage,
  RegisterPage,
  ResetPasswordPage,
} from './pages/account/EmailLinks'
import { AccountPage } from './pages/account/AccountPage'
import { HomePage } from './pages/account/HomePage'
import { MyOrdersPage } from './pages/account/MyOrdersPage'
import { SignInPage } from './pages/account/SignIn'
import { ApplicationPage } from './pages/ApplicationPage'
import { ApplyPage } from './pages/ApplyPage'
import { MarketHomePage, SearchPage } from './pages/guest/DiscoverPages'
import { OldMenuAddress } from './pages/guest/MenuPages'
import { PartnerPage } from './pages/guest/PartnerPage'
import { RestaurantPage } from './pages/guest/RestaurantPages'
import { TablePage, VisitPage } from './pages/guest/VisitPages'
import { NotFoundPage } from './pages/NotFoundPage'
import { StatusPage } from './pages/StatusPage'

function CrashPage() {
  const error = useRouteError()
  useEffect(() => console.error(error), [error])
  return (
    <main className="mx-auto max-w-xl px-6 py-16">
      <h1 className="text-2xl font-semibold">This page stopped working</h1>
      <button
        type="button"
        className="mt-4 text-brand underline"
        onClick={() => window.location.reload()}
      >
        Load it again
      </button>
    </main>
  )
}

type Manage = typeof import('./pages/manage')
type Platform = typeof import('./pages/platform')

// The staff areas are loaded only when opened, so a guest's phone does not download them.
function manage(name: keyof Manage): RouteObject['lazy'] {
  return async () => ({ Component: (await import('./pages/manage'))[name] })
}
function platform(name: keyof Platform): RouteObject['lazy'] {
  return async () => ({ Component: (await import('./pages/platform'))[name] })
}

export const routes: RouteObject[] = [
  {
    errorElement: <CrashPage />,
    hydrateFallbackElement: <Loading />,
    children: [
      {
        element: <CustomerLayout />,
        children: [
          { path: '/', element: <MarketHomePage /> },
          { path: '/restaurants', element: <SearchPage /> },
          { path: '/r/:slug', element: <RestaurantPage /> },
          { path: '/r/:slug/menu/:branchId', element: <OldMenuAddress /> },
          { path: '/r/:slug/t/:token', element: <TablePage /> },
          { path: '/r/:slug/visit', element: <VisitPage /> },
          { path: '/my-orders', element: <MyOrdersPage /> },
          { path: '/account', element: <AccountPage /> },
          { path: '/partner', element: <PartnerPage /> },
          { path: '/apply', element: <ApplyPage /> },
          { path: '/application', element: <ApplicationPage /> },
          { path: '/home', element: <HomePage /> },
          { path: '*', element: <NotFoundPage /> },
        ],
      },
      { path: '/status', element: <StatusPage /> },
      { path: '/login', element: <SignInPage /> },
      { path: '/register', element: <RegisterPage /> },
      { path: '/register/confirm', element: <RegisterConfirmPage /> },
      { path: '/forgot-password', element: <ForgotPasswordPage /> },
      { path: '/reset-password', element: <ResetPasswordPage /> },
      { path: '/join', element: <JoinPage /> },
      { path: '/ownership/confirm', element: <OwnershipConfirmPage /> },
      { path: '/ownership/accept', element: <OwnershipAcceptPage /> },
      { path: '/export/:restaurantId', lazy: manage('SuspendedExportPage') },
      { path: '/manage', element: <Navigate to="/home" replace /> },
      {
        path: '/manage/:restaurantId',
        lazy: manage('ManageLayout'),
        children: [
          { index: true, lazy: manage('OverviewPage') },
          {
            lazy: manage('BranchPage'),
            children: [
              { path: 'service', lazy: manage('ServicePage') },
              { path: 'kitchen', lazy: manage('KitchenPage') },
              { path: 'orders', lazy: manage('OrdersPage') },
              { path: 'tables', lazy: manage('TablesPage') },
              { path: 'menu-today', lazy: manage('BranchMenuPage') },
            ],
          },
          { path: 'menu', lazy: manage('MenuPage') },
          { path: 'settings', lazy: manage('SettingsPage') },
          { path: 'staff', lazy: manage('StaffPage') },
          { path: 'roles', lazy: manage('RolesPage') },
          { path: 'owners', lazy: manage('OwnersPage') },
          { path: 'audit-log', lazy: manage('AuditLogPage') },
          { path: 'export', lazy: manage('ExportPage') },
          { path: '*', element: <NotFoundPage /> },
        ],
      },
      {
        path: '/platform',
        lazy: platform('PlatformLayout'),
        children: [
          { index: true, lazy: platform('PlatformStart') },
          { path: 'applications', lazy: platform('ApplicationsPage') },
          { path: 'restaurants', lazy: platform('RestaurantsPage') },
          { path: 'staff', lazy: platform('PlatformStaffPage') },
          { path: 'audit-log', lazy: platform('PlatformAuditLogPage') },
          { path: 'settings', lazy: platform('PlatformSettingsPage') },
          { path: '*', element: <NotFoundPage /> },
        ],
      },
    ],
  },
]
