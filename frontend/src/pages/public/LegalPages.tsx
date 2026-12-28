import { Alert, Anchor, Container, List, Stack, Text, Title } from '@mantine/core'
import type { ReactNode } from 'react'

/** The privacy policy and terms of service (tessera.app/privacy, /terms). DRAFT text: Stripe's
 *  hosted billing pages link here, so they must exist, but a lawyer should review them first.
 *  "[Decide: …]" marks a choice the PRD still lists as open. */

function LegalPage({ title, updated, children }: { title: string; updated: string; children: ReactNode }) {
  return (
    <Container size="md" py={60}>
      <Alert color="yellow" mb="lg" title="Draft">
        Have this reviewed before relying on it. Items marked [Decide: …] are still open.
      </Alert>
      <Title order={2} mb={4}>{title}</Title>
      <Text c="dimmed" size="sm" mb="lg">Last updated {updated}</Text>
      <Stack gap="md">{children}</Stack>
      <Text size="sm" mt="xl">
        <Anchor href="/privacy">Privacy policy</Anchor> · <Anchor href="/terms">Terms of service</Anchor> ·{' '}
        <Anchor href="/data-locations">Where your data is stored</Anchor>
      </Text>
    </Container>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div>
      <Title order={4} mb={6}>{title}</Title>
      {children}
    </div>
  )
}

export function PrivacyPage() {
  return (
    <LegalPage title="Privacy policy" updated="[Decide: publication date]">
      <Text>
        Tessera is ticketing software that companies use for requests between their teams. This policy
        explains what personal information Tessera handles, why, and where it is kept. Tessera follows
        Canada's Personal Information Protection and Electronic Documents Act (PIPEDA).
      </Text>
      <Section title="Who is responsible">
        <Text>
          Each company that uses Tessera controls the information its people put into it (its tickets,
          comments and files). Tessera processes that information on the company's behalf. For questions
          about a company's tickets, contact that company's Tessera admin. For anything else, contact
          Tessera at [Decide: privacy contact email].
        </Text>
      </Section>
      <Section title="What Tessera collects">
        <List spacing={4}>
          <List.Item>Account details: your name and work email address, and your role in your company's Tessera.</List.Item>
          <List.Item>What your company's people write and upload: tickets, form answers, comments and files.</List.Item>
          <List.Item>Activity needed to run and secure the service: sign-ins, the history of changes to each ticket, and technical logs (IP address, browser, times).</List.Item>
          <List.Item>Billing details for the company (company name, billing contact, payment card), handled by Stripe.</List.Item>
        </List>
      </Section>
      <Section title="How it is used">
        <Text>
          To provide the service (showing tickets to the people allowed to see them, sending ticket emails,
          measuring SLAs and reports), to keep it secure (including scanning uploaded files for viruses), and to
          bill the company. Tessera does not sell personal information or use it for advertising.
        </Text>
      </Section>
      <Section title="Where it is stored">
        <Text>
          All customer data is stored in Canada, except billing details held by Stripe in the United States.
          Each company's data is kept separate from every other company's. The full list is on{' '}
          <Anchor href="/data-locations">where your data is stored</Anchor>.
        </Text>
      </Section>
      <Section title="Who can see it">
        <Text>
          Within your company, people see tickets as Tessera's permissions allow (for example, the teams a ticket
          belongs to). Tessera staff access a company's data only to support that company at its request, or to
          keep the service secure. Service providers that process data for Tessera are listed on the data
          locations page.
        </Text>
      </Section>
      <Section title="How long it is kept">
        <Text>
          While the company uses Tessera. After a company stops, its data is deleted [Decide: how long after
          cancellation, and whether the company can export it first].
        </Text>
      </Section>
      <Section title="Your rights">
        <Text>
          You can ask to see or correct the personal information Tessera holds about you, or complain about
          how it is handled, at [Decide: privacy contact email]. You may also contact the Office of the Privacy
          Commissioner of Canada.
        </Text>
      </Section>
    </LegalPage>
  )
}

export function TermsPage() {
  return (
    <LegalPage title="Terms of service" updated="[Decide: publication date]">
      <Text>
        These terms are an agreement between Tessera and the company that signs up (the "customer"). The person
        signing up confirms they may accept them for that company.
      </Text>
      <Section title="The service">
        <Text>
          Tessera hosts ticketing for the customer's teams: team spaces, ticket types with intake forms, SLAs,
          notifications, reports and an API. Tessera may improve or change features; it won't remove a core
          feature the customer relies on without reasonable notice.
        </Text>
      </Section>
      <Section title="Accounts">
        <Text>
          The customer's company admins decide who may use Tessera and are responsible for their people's use of
          it. Keep sign-in methods and API keys secret; tell Tessera promptly about any suspected misuse.
        </Text>
      </Section>
      <Section title="What Tessera is not for">
        <Text>
          Tessera is not designed for confidential or sensitive matters such as HR complaints, legal matters or
          investigations: ticket titles can be visible to other teams in the same company (for example when
          linking tickets). Don't use it for those, or for anything unlawful, for sending malware, or for
          overloading the service.
        </Text>
      </Section>
      <Section title="The customer's data">
        <Text>
          The customer owns what its people put into Tessera. Tessera uses it only to provide the service, as
          described in the <Anchor href="/privacy">privacy policy</Anchor>.
        </Text>
      </Section>
      <Section title="Fees">
        <Text>
          Tessera is billed monthly in Canadian dollars for each active user, plus each API key, as shown when
          subscribing; taxes are extra. Changes in users or keys are prorated. A pilot is free until the date
          agreed with Tessera; after it, the customer subscribes to keep using Tessera.
        </Text>
      </Section>
      <Section title="Ending">
        <Text>
          The customer can cancel at any time from the billing page; the subscription ends at the end of the
          paid period. Tessera may suspend an account for non-payment or a serious breach of these terms, after
          notice where reasonable. What happens to the data afterwards: see the privacy policy.
        </Text>
      </Section>
      <Section title="Responsibility">
        <Text>
          Tessera is provided "as is", without a guaranteed uptime during pilots. To the extent the law allows,
          Tessera's total liability is limited to the fees paid in the 12 months before the claim [Decide:
          confirm with counsel], and neither side is liable for indirect losses.
        </Text>
      </Section>
      <Section title="General">
        <Text>
          These terms are governed by the laws of [Decide: province] and the federal laws of Canada that apply
          there. Tessera will give notice of material changes to these terms before they take effect.
        </Text>
      </Section>
    </LegalPage>
  )
}
