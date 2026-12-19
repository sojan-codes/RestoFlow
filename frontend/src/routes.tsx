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
import { PaymentResultPage, ReceiptPage, SimulatedPaymentPage } from './pages/guest/PayPages'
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
          { path: '/r/:slug/payment/:paymentId', element: <PaymentResultPage /> },
          { path: '/my-orders', element: <MyOrdersPage /> },
          { path: '/account', element: <AccountPage /> },
          { path: '/partner', element: <PartnerPage /> },
          { path: '/apply', element: <ApplyPage /> },
          { path: '/application', element: <ApplicationPage /> },
          { path: '/home', element: <HomePage /> },
          { path: '*', element: <NotFoundPage /> },
        ],
      },
      { path: '/r/:slug/receipt/:token', element: <ReceiptPage /> },
      // Not inside the site's frame, because it plays another company.
      { path: '/simulated-payment/:reference', element: <SimulatedPaymentPage /> },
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
              { path: 'bills', lazy: manage('BillsPage') },
              { path: 'stock', lazy: manage('StockPage') },
              { path: 'purchases', lazy: manage('PurchasesPage') },
              { path: 'expenses', lazy: manage('ExpensesPage') },
              { path: 'close-day', lazy: manage('ShiftReportPage') },
              { path: 'reservations', lazy: manage('ReservationsPage') },
              { path: 'messages', lazy: manage('ConversationsPage') },
              { path: 'reviews', lazy: manage('ReviewsPage') },
              { path: 'complaints', lazy: manage('ComplaintsPage') },
              { path: 'team-chat', lazy: manage('TeamChatPage') },
              { path: 'shifts', lazy: manage('ShiftsPage') },
              { path: 'tasks', lazy: manage('TasksPage') },
              { path: 'tables', lazy: manage('TablesPage') },
              { path: 'floor-plan', lazy: manage('FloorPlanPage') },
              { path: 'menu-today', lazy: manage('BranchMenuPage') },
            ],
          },
          { path: 'menu', lazy: manage('MenuPage') },
          { path: 'offers', lazy: manage('OffersPage') },
          { path: 'loyalty', lazy: manage('LoyaltyPage') },
          { path: 'chatbot', lazy: manage('ChatbotPage') },
          { path: 'support', lazy: manage('SupportPage') },
          { path: 'reports', lazy: manage('ReportsPage') },
          { path: 'website', lazy: manage('SitePage') },
          { path: 'settings', lazy: manage('SettingsPage') },
          { path: 'staff', lazy: manage('StaffPage') },
          { path: 'roles', lazy: manage('RolesPage') },
          { path: 'pay', lazy: manage('PayrollPage') },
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
          { path: 'support', lazy: platform('PlatformSupportPage') },
          { path: 'analytics', lazy: platform('AnalyticsPage') },
          { path: 'plans', lazy: platform('PlansPage') },
          { path: 'staff', lazy: platform('PlatformStaffPage') },
          { path: 'audit-log', lazy: platform('PlatformAuditLogPage') },
          { path: 'settings', lazy: platform('PlatformSettingsPage') },
          { path: '*', element: <NotFoundPage /> },
        ],
      },
    ],
  },
]
