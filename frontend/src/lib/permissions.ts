import type { PermissionName } from './restaurant'

/** What each permission means, for the people who hand them out. */
export const PERMISSION: Record<PermissionName, string> = {
  'restaurant.settings': 'Change restaurant settings',
  'branch.manage': 'Manage branches',
  'payment_provider.manage': 'Manage payment providers',
  'ownership.manage': 'Manage owners',
  'data.export': 'Export data',
  'audit.view': 'Read the audit log',
  'support.request': 'Ask the platform for help',
  'staff.view': 'See staff',
  'staff.manage': 'Invite and manage staff',
  'role.manage': 'Manage roles',
  'shift.manage': 'Plan shifts',
  'task.manage': 'Assign tasks',
  'salary.manage': 'Manage salaries',
  'menu.edit': 'Edit the menu',
  'menu.availability': 'Mark items sold out',
  'table.view': 'See tables',
  'table.manage': 'Manage tables and QR codes',
  'table.status': 'Change table status',
  'floor.edit': 'Edit floor plans',
  'order.view': 'See orders',
  'order.create': 'Take orders',
  'order.update': 'Change orders and mark them served',
  'order.prioritize': 'Set order priority',
  'order.cancel': 'Cancel orders being prepared',
  'order.assign': 'Assign waiters',
  'order.transfer': 'Move guests to another table',
  'kitchen.view': 'See the kitchen screen',
  'kitchen.update': 'Update orders in the kitchen',
  'bill.view': 'See bills',
  'bill.manage': 'Create and split bills',
  'payment.record': 'Record payments',
  'refund.create': 'Give refunds',
  'discount.apply': 'Apply discounts',
  'discount.manage': 'Manage discounts and coupons',
  'stock.view': 'See stock',
  'stock.adjust': 'Adjust stock',
  'supplier.manage': 'Manage suppliers',
  'purchase.manage': 'Record purchases',
  'reservation.manage': 'Manage reservations',
  'complaint.manage': 'Handle complaints',
  'review.manage': 'Manage reviews',
  'conversation.handle': 'Answer customers',
  'conversation.takeover': 'Take over from the chatbot',
  'loyalty.manage': 'Manage the loyalty program',
  'site.edit': 'Edit the website',
  'expense.manage': 'Record expenses',
  'report.shift': 'Write shift reports',
  'report.finance': 'See financial reports',
  'report.staff': 'See staff reports',
}

const GROUPS: [string, string[]][] = [
  ['Staff', ['staff', 'role', 'shift', 'task', 'salary']],
  ['Menu and tables', ['menu', 'table', 'floor']],
  ['Orders and kitchen', ['order', 'kitchen']],
  ['Bills and payments', ['bill', 'payment', 'refund', 'discount']],
  ['Stock', ['stock', 'supplier', 'purchase']],
  ['Customers', ['reservation', 'complaint', 'review', 'conversation', 'loyalty']],
  ['Website', ['site']],
  ['Money and reports', ['expense', 'report', 'audit', 'support']],
]

export function grouped(names: string[]): [string, PermissionName[]][] {
  return GROUPS.map(([title, modules]): [string, PermissionName[]] => [
    title,
    names.filter((name) => modules.includes(name.split('.')[0]!)) as PermissionName[],
  ]).filter(([, found]) => found.length > 0)
}

export function permissionLabel(name: string) {
  return PERMISSION[name as PermissionName] ?? name
}
