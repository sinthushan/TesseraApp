import { Anchor, List } from '@mantine/core'
import { Article, H2, P, Points } from './Article'

export const PATH = '/articles/ticketing-canadian-data-residency'

export default function CanadianDataResidency() {
  return (
    <Article path={PATH}>
      <P>
        Requests between teams carry more personal information than people expect. A laptop order
        has a new hire's name, start date and home address. A finance request has banking details. An
        IT ticket has screenshots of someone's inbox. If you're a Canadian company choosing a tool to
        hold all of that, "where is our data stored?" is a fair first question.
      </P>
      <P>
        This article explains what to ask and why. It isn't legal advice: your privacy officer or
        lawyer can tell you what applies to your organization.
      </P>

      <H2>What Canadian rules say, in short</H2>
      <Points>
        <List.Item>
          <strong>Private companies (PIPEDA).</strong> Federal privacy law doesn't generally forbid
          storing personal information outside Canada. It does keep you accountable for information
          you hand to a service provider, wherever it's processed, and expects you to be open with
          people about it.
        </List.Item>
        <List.Item>
          <strong>Québec (Law 25).</strong> Before personal information is communicated outside
          Québec, organizations must assess the privacy impact first, including the protection it will
          get where it's going.
        </List.Item>
        <List.Item>
          <strong>Public bodies in some provinces.</strong> Nova Scotia, for example, requires public
          bodies and their service providers to store and access personal information only in Canada,
          with limited exceptions.
        </List.Item>
        <List.Item>
          <strong>Your own contracts.</strong> Many companies promise customers, or are required by
          clients, to keep data in Canada. This is often the strictest rule in practice.
        </List.Item>
      </Points>
      <P>
        In all of these cases, a tool that keeps data in Canada makes the answer simpler: there's no
        cross-border transfer to assess, explain or justify.
      </P>

      <H2>Where a ticketing tool actually keeps data</H2>
      <P>
        "Hosted in Canada" can mean only the main database. A ticketing tool stores data in more places
        than that, so ask about each one:
      </P>
      <Points>
        <List.Item><strong>The database</strong>: tickets, comments, form answers and user accounts.</List.Item>
        <List.Item><strong>File attachments</strong>: often in separate storage, sometimes in another region.</List.Item>
        <List.Item><strong>Backups</strong>: copies are sometimes kept in a second region for disaster recovery.</List.Item>
        <List.Item><strong>Email</strong>: the service that sends notifications sees the ticket text it sends.</List.Item>
        <List.Item><strong>Logs</strong>: application logs can contain names, emails and IP addresses.</List.Item>
        <List.Item><strong>Search and AI features</strong>: these may send ticket text to another service or region.</List.Item>
        <List.Item><strong>Support access</strong>: who at the vendor can see your data, and from where.</List.Item>
      </Points>

      <H2>Questions to ask any vendor</H2>
      <Points ordered>
        <List.Item>Which region holds our database, files, backups and logs? Is any of it copied elsewhere?</List.Item>
        <List.Item>Which outside services (subprocessors) receive our data, and where are they?</List.Item>
        <List.Item>What does the content delivery network cache, if you use one? Does it ever cache our data?</List.Item>
        <List.Item>Is our data encrypted at rest and in transit, and who manages the keys?</List.Item>
        <List.Item>How long is data kept after we leave, and how do we get a copy?</List.Item>
        <List.Item>
          Who owns the hosting provider? Data stored in Canada by a provider based elsewhere is still
          in Canada, but if foreign legal reach matters to you, ask how the vendor handles requests
          for data.
        </List.Item>
      </Points>

      <H2>How Tesserari answers them</H2>
      <P>
        Tesserari runs on Amazon Web Services in Canada (Central), in Montréal. The database, file
        attachments, backups, outgoing email and logs all stay in that region. The one outside
        service that receives any of your data is Stripe, in the United States, and only for
        billing: the company name, the admin's email and the card, never ticket content. The public
        website's code is served from a global network so pages load
        quickly, but requests to the app pass straight through to Canada and are never cached. Each
        company's data is kept in its own separate part of the database.
      </P>
      <P>
        The full list is on our <Anchor href="/data-locations">data locations page</Anchor>, including
        the two pieces of the website's delivery network that AWS requires outside Canada (its
        certificate and firewall rules) and why neither holds customer data. If
        your requests still arrive by email, see{' '}
        <Anchor href="/articles/stop-handling-team-requests-by-email">six steps to stop handling team
        requests by email</Anchor>.
      </P>
    </Article>
  )
}
