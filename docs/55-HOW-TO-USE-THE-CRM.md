# How to use the Realtor Estates CRM

Written for a new team member with no training. Each journey is one page. Button and menu
names below are the names you will see on the screen. Version 1.41.3.

If something is unclear, ask your **owner**. Every label here was checked against the app
code in `web/js/`. If the app changes, update this page in the same change.

---

## Journey 1: Sign in

1. Open the web address your owner gave you.
2. Type your **work email** and your **password**.
3. Press **Sign in**.
4. If the app asks for a second check, type the 6-digit code from your authenticator app.

Forgot your password? Ask your owner for help. An email reset link is planned but not yet
available.

---

## Journey 2: Find your way around

The left menu has these areas, from top to bottom:

| Menu item | What it is for |
|---|---|
| **Today** | Start here. Who needs you now. |
| **Messages** | Chats with buyers. |
| **Contacts** | Every lead and buyer. |
| **Deals** | Sales in progress. The **Deal board** is the main view. |
| **Properties** | Your projects. **Plots & flats** shows each unit's colour. |
| **Marketing** | Website and forms, ads, social posts, partners, research. |
| **Reports** | **Overview** and **Forecast**. |
| **Settings** | **My account** for everyone. Other items appear only for some roles. |

Items you cannot use do not appear in your menu. This is on purpose.

---

## Journey 3: Start your day on Today

1. Click **Today** in the menu. It opens **My day**.
2. The top of the page shows **N to reply**. This is the number of people who need an answer
   now. The same number appears as the badge next to **Today** in the menu.
3. Work down the **Reply now** section. It lists two kinds of people:
   - First, people **waiting too long** (red). Press **Reply now** on their row to open them.
   - Then **new leads** (blue) who still have time. Press **Reply** on their row.
4. Then the other sections: **Overdue to-dos** (press **Done** when finished), **Missed calls**,
   **Site visits today** (or **Next site visits**), **Hot leads**, **Deals waiting for you**,
   and **To-do** (later tasks).
5. To see everyone in a section, press **See all** at the right of its heading.

The number next to **Reply now** is the same as the number at the top and the menu badge. To-dos
are not counted in it.

---

## Journey 4: Work with a lead

1. Click **Contacts**, then **All contacts**. (Or press a name on **Today**.)
2. Press the lead's name. Details open in a panel.
3. Use the buttons in the panel:
   - **WhatsApp**, **Voice note** or **Email** to reach them.
   - **Write with AI** to draft a message. It is available only when the lead has agreed to be
     contacted.
   - **Open contact** from a deal to go to the person.
4. Scroll the panel to see the history of messages and notes.

Do not contact a buyer who has not agreed to be contacted.

---

## Journey 5: Move a deal forward

1. Click **Deals**. The **Deal board** opens.
2. Drag a card to the next column. The board hint says: "Drag a card, or pick a step, to move a
   deal forward."
3. To book a visit, open the **Book a site visit** dialog. Pick the buyer, the property, the date
   and time, then save.

---

## Journey 6: Delete a lead (owner and manager only)

Use this only for a duplicate, a wrong entry, or a lead who asked to be removed.

1. Open the lead (**Contacts** → press the name).
2. In the panel, open **Delete this lead**.
3. Press **Delete lead…**. A box opens and says what will happen.
4. Optional: type a reason in **Why? (optional)**.
5. Type **DELETE** in capital letters in **Type DELETE to confirm**.
6. Press **Delete lead**. To cancel, press **Keep lead**.
7. If the app asks you to confirm it is you, follow the prompt.

Rules:
- A lead that still has an **open deal** cannot be deleted. Mark the deal **won** or **lost** first.
- The lead leaves your pipeline and reminders straight away.
- Agents, viewers and admins do not see the delete option.

---

## Journey 7: Restore a lead from the bin (owner and manager only)

Deleted leads wait in the bin, which is the **Deleted leads** list under Contacts. They are not in your contact list.

1. Click **Contacts**, then **Deleted leads**.
2. Find the lead. It shows **Restore until** and a date.
3. Press **Restore**.

After **15 days** in the bin the lead is removed for good and cannot be restored.

---

## Journey 7b: Suspend the business (owner only)

Use this only in an emergency, for example if an account is being misused. Team members other
than owners cannot sign in while the business is suspended.

1. Click **Settings**, then **Team & billing**. This is the **Owner controls** page.
2. The card **Suspend <business name>** lists the people who will be signed out, and how many
   owners keep access.
3. Press **Suspend <business name>…**. In the box that opens:
   - write why (at least 10 characters),
   - type the business name exactly as shown, to confirm,
   - press **Suspend <business name>**, then confirm it is you (password or authenticator code).

Everyone except owners is signed out straight away. Owners keep access.
To turn it back on: open **Owner controls**, press **Turn <business name> back on**, and confirm
it is you. Nothing is deleted.

---

## Journey 7c: Change what my Today page shows

1. Click **Today** in the left menu.
2. Click **Customise** at the top right.
3. For each card, press **Hide** or **Show**. Use **Up** and **Down** to change the order.
4. Press **Save my Home**.

To go back to the standard page, open **Customise** and press **Put back the standard layout**.
Only you see your layout. The numbers come from the same records you can already open.

---

## Journey 8: Who sees what

Menu items and buttons depend on your role. The server enforces this on every request, not
only on the screen.

| Role | Examples of what is available |
|---|---|
| Viewer, Agent | Today, Messages, Contacts, Deals, Properties, My account. |
| Manager | All of the above, plus **Approvals**, **Deleted leads**, **AI helpers**, **Automations**, and deleting and restoring leads. |
| Admin | All of the above, plus **Connections** and **Security**. Admin cannot delete leads. |
| Owner | All of the above, plus **Team & billing**. |

If an item you need is missing, ask your owner.

---

## Coming next (not yet in the app)

These are planned and recorded in `docs/53`, section 14. Do not look for them yet:

- Forgot password, with an email reset link.
- Owner "view as a user" to fix a problem, with a reason, a 30-minute limit and a visible banner.
- Choosing your own home page, menu order and tabs.
- A built-in guide inside the app (this page is the first version).

---

## Words you will see

- **Lead** or **contact**: a person who asked about a property.
- **Deal**: a sale in progress.
- **Stage** or **step**: where a deal or lead is now.
- **Consent**: the buyer's agreement to be contacted.
- **Restore until**: the last day a deleted lead can be brought back.
