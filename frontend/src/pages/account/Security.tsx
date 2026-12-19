import { useQueryClient } from '@tanstack/react-query'
import { Copy, KeyRound, Printer, ShieldCheck, ShieldOff } from 'lucide-react'
import { QRCodeSVG } from 'qrcode.react'
import { useState } from 'react'

import { apiPost, type Schemas } from '../../api/client'
import { Field, Form, fieldErrors } from '../../components/form'
import { Badge, Button, Card, Dialog, Notice } from '../../components/ui'
import { useAction, useHelpers } from '../../lib/action'
import type { Me } from '../../lib/session'

type Setup = Schemas['TwoFactorSetup']
type Codes = Schemas['RecoveryCodes']

/** Password and two-factor sign-in of one's own account. */
export function Security({ me }: { me: Me }) {
  const [open, setOpen] = useState<'password' | 'on' | 'off' | 'codes' | null>(null)
  const close = () => setOpen(null)
  return (
    <Card className="mt-6">
      <h2 className="text-lg font-bold">Security</h2>
      <div className="mt-4 divide-y divide-line">
        <div className="flex flex-wrap items-center gap-4 pb-4">
          <div className="mr-auto">
            <p className="font-semibold">Password</p>
            <p className="text-muted">Changing it signs out every other device.</p>
          </div>
          <Button onClick={() => setOpen('password')}>
            <KeyRound aria-hidden /> Change password
          </Button>
        </div>
        <div className="flex flex-wrap items-center gap-4 pt-4">
          <div className="mr-auto max-w-md">
            <p className="flex items-center gap-2 font-semibold">
              Two-factor sign-in
              {me.has_two_factor && (
                <Badge tone="good" icon={ShieldCheck}>
                  On
                </Badge>
              )}
            </p>
            <p className="text-muted">
              After your password, an app on your phone gives you a code. So a stolen password alone
              opens nothing.
            </p>
          </div>
          {me.has_two_factor ? (
            <span className="flex flex-wrap gap-2">
              <Button onClick={() => setOpen('codes')}>New recovery codes</Button>
              <Button variant="danger" onClick={() => setOpen('off')}>
                <ShieldOff aria-hidden /> Turn off
              </Button>
            </span>
          ) : (
            <Button variant="primary" onClick={() => setOpen('on')}>
              <ShieldCheck aria-hidden /> Turn on
            </Button>
          )}
        </div>
      </div>
      {open === 'password' && <PasswordDialog onClose={close} />}
      {open === 'on' && (
        <Dialog title="Turn on two-factor sign-in" onClose={close}>
          <TwoFactorSetup onDone={close} />
        </Dialog>
      )}
      {open === 'off' && <OffDialog onClose={close} />}
      {open === 'codes' && <NewCodesDialog onClose={close} />}
    </Card>
  )
}

function PasswordDialog({ onClose }: { onClose: () => void }) {
  const save = useAction(
    (values: Record<string, string>) => apiPost('/auth/password/', values),
    { success: 'Your password is changed', onSuccess: onClose },
  )
  return (
    <Dialog title="Change password" onClose={onClose}>
      <Form onSubmit={save.mutate} error={save.error}>
        <Field
          name="password"
          label="New password"
          type="password"
          autoComplete="new-password"
          minLength={10}
          maxLength={128}
          hint="At least 10 characters. A few random words are easy to remember."
          errors={fieldErrors(save.error)}
        />
        <Button type="submit" variant="primary" busy={save.isPending}>
          Save
        </Button>
      </Form>
    </Dialog>
  )
}

const ONE_TIME = {
  inputMode: 'numeric',
  autoComplete: 'one-time-code',
  maxLength: 20,
} as const

/** In three steps: scan, type a first code, keep the recovery codes. */
export function TwoFactorSetup({ onDone }: { onDone: () => void }) {
  const client = useQueryClient()
  const begin = useAction(() => apiPost<Setup>('/auth/two-factor/begin/'))
  const confirm = useAction((values: Record<string, string>) =>
    apiPost<Codes>('/auth/two-factor/confirm/', values),
  )
  if (confirm.data) {
    return (
      <RecoveryCodes
        codes={confirm.data.recovery_codes}
        onDone={() => {
          // Only now, because the page behind this one changes with it.
          void client.invalidateQueries({ queryKey: ['me'] })
          onDone()
        }}
      />
    )
  }
  if (!begin.data) {
    return (
      <Form onSubmit={() => begin.mutate()} error={begin.error}>
        <p>
          You need an authenticator app on your phone, such as Aegis, 2FAS or Google Authenticator.
          Many password managers can do it too. They are free.
        </p>
        <Button type="submit" variant="primary" busy={begin.isPending}>
          I have an app
        </Button>
      </Form>
    )
  }
  return (
    <Form onSubmit={confirm.mutate} error={confirm.error}>
      <p>
        <strong>1.</strong> Scan this with the app.
      </p>
      <QRCodeSVG
        value={begin.data.address}
        size={188}
        marginSize={2}
        title="QR code for the authenticator app"
        className="mx-auto rounded-md border border-line"
      />
      <details className="text-sm text-muted">
        <summary>I cannot scan it</summary>
        <p className="mt-2">
          Type this key into the app:{' '}
          <code className="font-semibold break-all text-ink">
            {begin.data.secret.match(/.{1,4}/g)!.join(' ')}
          </code>
        </p>
      </details>
      <Field
        name="code"
        label="2. Type the six digits it shows"
        {...ONE_TIME}
        errors={fieldErrors(confirm.error)}
      />
      <Button type="submit" variant="primary" busy={confirm.isPending}>
        Turn it on
      </Button>
    </Form>
  )
}

function RecoveryCodes({ codes, onDone }: { codes: string[]; onDone: () => void }) {
  const { say } = useHelpers()
  return (
    <div className="space-y-5">
      <Notice tone="warn">
        Keep these codes somewhere safe, but not only on your phone. Each one signs you in once, if
        you lose the phone. They are shown only now.
      </Notice>
      <ul className="tabular grid grid-cols-2 gap-x-6 gap-y-1 rounded-lg bg-canvas p-4 text-center font-mono text-lg">
        {codes.map((code) => (
          <li key={code}>{code}</li>
        ))}
      </ul>
      <div className="flex flex-wrap gap-2">
        <Button
          onClick={() => {
            void navigator.clipboard.writeText(codes.join('\n')).then(() => say('Copied'))
          }}
        >
          <Copy aria-hidden /> Copy
        </Button>
        <Button onClick={() => window.print()}>
          <Printer aria-hidden /> Print
        </Button>
        <Button variant="primary" className="ml-auto" onClick={onDone}>
          I have kept them
        </Button>
      </div>
    </div>
  )
}

function OffDialog({ onClose }: { onClose: () => void }) {
  const off = useAction(
    (values: Record<string, string>) => apiPost('/auth/two-factor/off/', values),
    { refresh: [['me']], success: 'Two-factor sign-in is off', onSuccess: onClose },
  )
  return (
    <Dialog title="Turn off two-factor sign-in" onClose={onClose}>
      <Form onSubmit={off.mutate} error={off.error}>
        <p>Then your password alone opens your account.</p>
        <Field
          name="code"
          label="Code from the app, or a recovery code"
          {...ONE_TIME}
          inputMode="text"
          errors={fieldErrors(off.error)}
        />
        <Button type="submit" variant="danger" busy={off.isPending}>
          Turn it off
        </Button>
      </Form>
    </Dialog>
  )
}

function NewCodesDialog({ onClose }: { onClose: () => void }) {
  const make = useAction(() => apiPost<Codes>('/auth/two-factor/recovery-codes/'))
  return (
    <Dialog title="New recovery codes" onClose={onClose}>
      {make.data ? (
        <RecoveryCodes codes={make.data.recovery_codes} onDone={onClose} />
      ) : (
        <Form onSubmit={() => make.mutate()} error={make.error}>
          <p>The codes you have now stop working.</p>
          <Button type="submit" variant="primary" busy={make.isPending}>
            Make new ones
          </Button>
        </Form>
      )}
    </Dialog>
  )
}

/** Instead of a workplace, until someone with much power has set up the second factor. */
export function TwoFactorGate() {
  return (
    <main className="mx-auto max-w-lg px-5 py-12">
      <span className="grid size-14 place-items-center rounded-full bg-brand-soft text-brand">
        <ShieldCheck className="size-7" aria-hidden />
      </span>
      <h1 className="mt-5 text-3xl font-bold tracking-tight">One more step to keep this safe</h1>
      <p className="mt-2 mb-6 text-muted">
        You can see and change a lot here, so your password alone is not enough. Setting this up
        takes two minutes.
      </p>
      <Card>
        <TwoFactorSetup onDone={() => {}} />
      </Card>
    </main>
  )
}
