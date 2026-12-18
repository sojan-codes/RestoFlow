import { useQuery } from '@tanstack/react-query'
import { useParams } from 'react-router'

import { apiDownload, apiGet, apiPost, type Schemas } from '../../api/client'
import {
  Badge,
  Button,
  ButtonLink,
  Empty,
  ErrorNotice,
  Loading,
  PageHeader,
  Table,
} from '../../components/ui'
import { useAction } from '../../lib/action'
import { formatDateTime } from '../../lib/format'
import { SignedIn } from '../account/SignIn'

const STATUS = {
  requested: <Badge tone="info">Being prepared</Badge>,
  ready: <Badge tone="good">Ready</Badge>,
  failed: <Badge tone="bad">Failed</Badge>,
  expired: <Badge>Deleted</Badge>,
}

/** Takes the ID from the address, because it must also work while the restaurant is suspended. */
export function ExportPage() {
  const { restaurantId = '' } = useParams()
  const path = `/restaurants/${restaurantId}/exports/`
  const key = ['exports', restaurantId]
  const exports = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => apiGet<Schemas['ExportList']>(path, signal),
    refetchInterval: (query) =>
      query.state.data?.results.some((entry) => entry.status === 'requested') ? 3000 : false,
  })
  const ask = useAction(() => apiPost(path), {
    refresh: [key],
    success: 'We will email you when it is ready',
  })
  const download = useAction((id: string) => apiDownload(`${path}${id}/download/`, 'export.zip'))
  const rows = exports.data?.results
  return (
    <>
      <PageHeader
        title="Data export"
        intro="A copy of everything this restaurant has stored. It holds names and email addresses, so keep it safe. Each file is deleted after 24 hours."
        actions={
          <Button variant="primary" busy={ask.isPending} onClick={() => ask.mutate()}>
            Request an export
          </Button>
        }
      />
      <ErrorNotice error={ask.error ?? download.error ?? exports.error} />
      {exports.isPending && <Loading />}
      {rows?.length === 0 && <Empty title="No exports in the last 30 days" />}
      {!!rows?.length && (
        <Table head={['Requested', 'Status', 'Size', '']}>
          {rows.map((entry) => (
            <tr key={entry.id}>
              <td>{formatDateTime(entry.created_at)}</td>
              <td>
                {STATUS[entry.status]}
                {entry.status === 'ready' && entry.expires_at && (
                  <span className="block text-sm text-muted">
                    until {formatDateTime(entry.expires_at)}
                  </span>
                )}
              </td>
              <td>{entry.size ? `${Math.ceil(entry.size / 1024)} kB` : ''}</td>
              <td className="text-right">
                {entry.status === 'ready' && (
                  <Button
                    size="small"
                    busy={download.isPending}
                    onClick={() => download.mutate(entry.id)}
                  >
                    Download
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </Table>
      )}
    </>
  )
}

export function SuspendedExportPage() {
  return (
    <SignedIn>
      {() => (
        <main className="mx-auto max-w-3xl px-6 py-12">
          <ExportPage />
          <ButtonLink to="/home" className="mt-6">
            Back to my account
          </ButtonLink>
        </main>
      )}
    </SignedIn>
  )
}
