import { Anchor, List } from '@mantine/core'
import { Article, H2, P, Points } from './Article'

export const PATH = '/articles/stop-handling-team-requests-by-email'

export default function StopHandlingRequestsByEmail() {
  return (
    <Article path={PATH}>
      <P>
        Most teams inside a company run a small service desk without calling it one. Operations
        orders laptops and books rooms. Finance pays vendors and answers expense questions. IT resets
        passwords. People reach them the easiest way they know: an email, a chat message, or a word
        in the hallway.
      </P>
      <P>
        That works while the team is small and the requests are few. Then the same problems start to
        show, and they show up in the same order almost everywhere.
      </P>

      <H2>What goes wrong with requests by email</H2>
      <Points>
        <List.Item>
          <strong>The first message is missing something.</strong> "Can we get a laptop for the new
          hire?" leaves out the start date, the role and where to ship it. The team replies with
          questions, waits, and starts a day or two late.
        </List.Item>
        <List.Item>
          <strong>Nobody is clearly on it.</strong> When a request goes to a shared inbox or three
          people at once, everyone assumes someone else has it, or two people do the same work.
        </List.Item>
        <List.Item>
          <strong>The requester can't see progress.</strong> So they send "any update?", which is
          another message for the team to answer.
        </List.Item>
        <List.Item>
          <strong>Work disappears with people.</strong> When someone is on holiday or leaves, their
          half-finished requests sit in a mailbox nobody else reads.
        </List.Item>
        <List.Item>
          <strong>Nobody can say how the team is doing.</strong> How many requests came in last
          month? How long did they take? Which kind always needs chasing? Email can't answer.
        </List.Item>
      </Points>

      <H2>Six steps away from the inbox</H2>
      <P>
        You don't need a big project to fix this. The steps below work with a spreadsheet and a shared
        form, and they are the same ones a ticketing tool automates.
      </P>
      <Points ordered>
        <List.Item>
          <strong>List what people ask your team for.</strong> Go through the last month of messages
          and group them. Most teams find that a handful of request types make up most of the work.
        </List.Item>
        <List.Item>
          <strong>For each of the top three, write down what you always end up asking.</strong> For a
          new laptop: start date, role, delivery address, any special software. That list is your
          form.
        </List.Item>
        <List.Item>
          <strong>Publish one form per request type, and make those answers required.</strong> A
          request that arrives complete can be started the same day.
        </List.Item>
        <List.Item>
          <strong>Give every request one owner and a status.</strong> "New", "In progress", "Waiting
          on requester" and "Done" are enough to start. The requester should be able to see both.
        </List.Item>
        <List.Item>
          <strong>Send requests back instead of replying around them.</strong> If something is still
          missing, return the request to the person who asked, with the question attached, so it stays
          in one place.
        </List.Item>
        <List.Item>
          <strong>Set a response target and measure one number.</strong> Pick a realistic target, such
          as a first response within one business day. Then track the share of requests that arrive
          complete, with nothing to chase. When that share goes up, your forms are working.
        </List.Item>
      </Points>

      <H2>Keep email for conversations</H2>
      <P>
        Email is good for discussion and bad for queues. Once requests have their own place, people can
        still get email updates about them, but the request itself, its owner and its history stay
        together, visible to the team and the person who asked.
      </P>
      <P>
        This is the problem Tesserari was built for: each team publishes its request types with the
        fields it needs, requests arrive complete and owned, and the team can see how it's doing. If
        where your data is stored matters to you, read{' '}
        <Anchor href="/articles/ticketing-canadian-data-residency">what Canadian data residency means
        for a ticketing tool</Anchor>.
      </P>
    </Article>
  )
}
