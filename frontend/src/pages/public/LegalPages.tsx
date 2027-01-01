import { Anchor, Box, List, Stack, Text, Title } from '@mantine/core'
import type { ReactNode } from 'react'
import PublicFrame from '../../components/PublicFrame'

/** The privacy policy and terms of service (tesserari.com/privacy, /terms). Stripe's hosted
 *  billing pages link here. When the text changes, update UPDATED. */

const UPDATED = 'January 1, 2027'
const PRIVACY_EMAIL = 'admin@tesserari.com'

function LegalPage({ title, children }: { title: string; children: ReactNode }) {
  return (
    <PublicFrame size={720}>
      <Box maw={680}>
        <Title order={1} fz={40} mb={6} style={{ letterSpacing: '-0.02em' }}>{title}</Title>
        <Text c="dimmed" size="sm" mb={36}>Last updated {UPDATED}</Text>
        <Stack gap={28} fz="md" lh={1.65}>{children}</Stack>
      </Box>
    </PublicFrame>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section>
      <Title order={2} fz={20} mb={8}>{title}</Title>
      {children}
    </section>
  )
}

export function PrivacyPage() {
  return (
    <LegalPage title="Privacy policy">
      <Text>
        Tesserari is ticketing software that companies use for requests between their teams. This policy
        explains what personal information Tesserari handles, why, and where it is kept. Tesserari follows
        Canada's Personal Information Protection and Electronic Documents Act (PIPEDA).
      </Text>
      <Section title="Who is responsible">
        <Text>
          Each company that uses Tesserari controls the information its people put into it (its tickets,
          comments and files). Tesserari processes that information on the company's behalf. For questions
          about a company's tickets, contact that company's Tesserari admin. For anything else, contact
          Tesserari at <Anchor href={`mailto:${PRIVACY_EMAIL}`}>{PRIVACY_EMAIL}</Anchor>.
        </Text>
      </Section>
      <Section title="What Tesserari collects">
        <List spacing={4}>
          <List.Item>Account details: your name and work email address, and your role in your company's Tesserari.</List.Item>
          <List.Item>What your company's people write and upload: tickets, form answers, comments and files.</List.Item>
          <List.Item>Activity needed to run and secure the service: sign-ins, the history of changes to each ticket, and technical logs (IP address, browser, times).</List.Item>
          <List.Item>Billing details for the company (company name, billing contact, payment card), handled by Stripe.</List.Item>
          <List.Item>If you ask for a pilot: your name, work email, company, its size and anything you tell us, used only to set up the pilot and reply to you, and deleted on request.</List.Item>
        </List>
      </Section>
      <Section title="How it is used">
        <Text>
          To provide the service (showing tickets to the people allowed to see them, sending ticket emails,
          measuring SLAs and reports), to keep it secure (including scanning uploaded files for viruses), and to
          bill the company. Tesserari does not sell personal information or use it for advertising.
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
          Within your company, people see tickets as Tesserari's permissions allow (for example, the teams a ticket
          belongs to). Tesserari staff access a company's data only to support that company at its request, or to
          keep the service secure. Service providers that process data for Tesserari are listed on the data
          locations page.
        </Text>
      </Section>
      <Section title="How long it is kept">
        <Text>
          While the company uses Tesserari. When its subscription or pilot ends, its data is deleted within 30
          days; until then, the company's admin can ask for a copy. Copies in backups expire on their own
          schedule afterwards: database backups after 14 days, and earlier versions of files after 30 days.
          Technical logs are kept for 90 days.
        </Text>
      </Section>
      <Section title="Your rights">
        <Text>
          You can ask to see or correct the personal information Tesserari holds about you, or complain about
          how it is handled, at <Anchor href={`mailto:${PRIVACY_EMAIL}`}>{PRIVACY_EMAIL}</Anchor>. You may also contact the Office of the Privacy
          Commissioner of Canada.
        </Text>
      </Section>
    </LegalPage>
  )
}

export function TermsPage() {
  return (
    <LegalPage title="Terms of service">
      <Text>
        These terms are an agreement between Tesserari and the company that signs up (the "customer"). The person
        signing up confirms they may accept them for that company.
      </Text>
      <Section title="The service">
        <Text>
          Tesserari hosts ticketing for the customer's teams: team spaces, ticket types with intake forms, SLAs,
          notifications, reports and an API. Tesserari may improve or change features; it won't remove a core
          feature the customer relies on without reasonable notice.
        </Text>
      </Section>
      <Section title="Accounts">
        <Text>
          The customer's company admins decide who may use Tesserari and are responsible for their people's use of
          it. Keep sign-in methods and API keys secret; tell Tesserari promptly about any suspected misuse.
        </Text>
      </Section>
      <Section title="What Tesserari is not for">
        <Text>
          Tesserari is not designed for confidential or sensitive matters such as HR complaints, legal matters or
          investigations: ticket titles can be visible to other teams in the same company (for example when
          linking tickets). Don't use it for those, or for anything unlawful, for sending malware, or for
          overloading the service.
        </Text>
      </Section>
      <Section title="The customer's data">
        <Text>
          The customer owns what its people put into Tesserari. Tesserari uses it only to provide the service, as
          described in the <Anchor href="/privacy">privacy policy</Anchor>.
        </Text>
      </Section>
      <Section title="Fees">
        <Text>
          Tesserari is billed monthly in Canadian dollars for each person in at least one team (the people who
          work requests; people who only make requests aren't billed), plus each API key, as shown when
          subscribing; taxes are extra. Changes in team members or keys are prorated. A pilot is free until the date
          agreed with Tesserari; after it, the customer subscribes to keep using Tesserari.
        </Text>
      </Section>
      <Section title="Ending">
        <Text>
          The customer can cancel at any time from the billing page; the subscription ends at the end of the
          paid period. Tesserari may suspend an account for non-payment or a serious breach of these terms, after
          notice where reasonable. What happens to the data afterwards: see the privacy policy.
        </Text>
      </Section>
      <Section title="Responsibility">
        <Text>
          Tesserari is provided "as is", without a guaranteed uptime during pilots. To the extent the law allows,
          Tesserari's total liability is limited to the fees paid in the 12 months before the claim, and neither
          side is liable for indirect losses.
        </Text>
      </Section>
      <Section title="General">
        <Text>
          These terms are governed by the laws of Ontario and the federal laws of Canada that apply
          there. Tesserari will give notice of material changes to these terms before they take effect.
        </Text>
      </Section>
    </LegalPage>
  )
}
