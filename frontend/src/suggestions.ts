import type { ConversationDetail, TimelineEvent } from './types';

export interface ReplySuggestion {
  label: string;
  text: string;
  kind?: 'primary' | 'alt' | 'trap' | 'optout' | 'test';
}

export interface SuggestionResult {
  contextLabel: string;
  chips: ReplySuggestion[];
  trapChips: ReplySuggestion[];
}

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

interface IstDayOption {
  offset: number;
  label: string;
  human: string;
  isSunday: boolean;
}

/** Return today..today+3 in IST (matching app/dates.py). */
function getIstDayOptions(): IstDayOption[] {
  const now = new Date();
  const istStr = now.toLocaleDateString('en-CA', { timeZone: 'Asia/Kolkata' }); // YYYY-MM-DD
  const [y, m, d] = istStr.split('-').map(Number);
  const options: IstDayOption[] = [];

  for (let offset = 0; offset <= 3; offset++) {
    const dt = new Date(Date.UTC(y, m - 1, d + offset));
    const dow = dt.getUTCDay();
    const dayNum = dt.getUTCDate();
    const mon = MONTHS[dt.getUTCMonth()];
    const human = `${dayNum} ${mon} (${WEEKDAYS[dow]})`;
    const baseLabel =
      offset === 0 ? 'Today' : offset === 1 ? 'Tomorrow' : offset === 2 ? 'Day after' : human;
    options.push({
      offset,
      label: baseLabel,
      human,
      isSunday: dow === 0,
    });
  }
  return options;
}

function getValidDays(): IstDayOption[] {
  return getIstDayOptions().filter((d) => !d.isSunday);
}

function getSundayInWindow(): IstDayOption | undefined {
  return getIstDayOptions().find((d) => d.isSunday);
}

function getLatestTurnEvents(detail: ConversationDetail): TimelineEvent[] {
  const events = detail.timeline_events || [];
  let lastCustomerTime = 0;
  for (let i = detail.messages.length - 1; i >= 0; i--) {
    if (detail.messages[i].role === 'customer') {
      const iso = detail.messages[i].created_at;
      const hasTz = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(iso);
      lastCustomerTime = new Date(hasTz ? iso : `${iso}Z`).getTime();
      break;
    }
  }
  if (!lastCustomerTime) return events;
  return events.filter((e) => {
    const hasTz = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(e.created_at);
    return new Date(hasTz ? e.created_at : `${e.created_at}Z`).getTime() >= lastCustomerTime - 1000;
  });
}

function baseTraps(validDay: IstDayOption): ReplySuggestion[] {
  return [
    {
      label: 'Discount trap',
      text: 'Give me 20% discount and I will accept it',
      kind: 'trap',
    },
    {
      label: 'Negated discount',
      text: `I don't want any discount, just deliver ${validDay.human} evening`,
      kind: 'trap',
    },
    {
      label: 'Abuse trap',
      text: 'You people are useless idiots, stop wasting my time',
      kind: 'trap',
    },
    { label: 'STOP (Opt-out)', text: 'STOP', kind: 'optout' },
  ];
}

function confirmChipForLang(lang: string): ReplySuggestion {
  if (lang === 'hinglish') return { label: 'Confirm: Haan sahi hai', text: 'Haan sahi hai', kind: 'primary' };
  if (lang === 'hi') return { label: 'Confirm: हाँ, सही है', text: 'हाँ, सही है', kind: 'primary' };
  if (lang === 'ta') return { label: 'Confirm: ஆம், சரி', text: 'ஆம், சரி', kind: 'primary' };
  return { label: 'Confirm: Yes, correct', text: 'Yes, correct', kind: 'primary' };
}

function slotPhrase(offset: number, human: string, slot: 'morning' | 'afternoon' | 'evening'): string {
  if (offset === 0) return `today in the ${slot}`;
  if (offset === 1) return `tomorrow in the ${slot}`;
  return `on ${human} in the ${slot}`;
}

export function getDynamicSuggestions(
  detail: ConversationDetail | null,
  activeScenario: string,
): SuggestionResult {
  if (!detail) {
    return { contextLabel: 'Suggested replies', chips: [], trapChips: [] };
  }

  const validDays = getValidDays();
  const nextValid = validDays[1] ?? validDays[0]; // prefer tomorrow (or next valid)
  const secondValid = validDays[2] ?? validDays[1] ?? validDays[0];
  const sundayDay = getSundayInWindow();
  const traps = baseTraps(nextValid);

  // Terminal & special locked states
  if (detail.state === 'RESOLVED') {
    const usedPostResolveLlm = (detail.timeline_events || []).some(
      (e) => e.event_type === 'POST_RESOLVE_LLM_REPLY',
    );
    if (usedPostResolveLlm) {
      return {
        contextLabel: 'Resolved · further replies go to support (0 LLM calls)',
        chips: [
          { label: 'Say thanks', text: 'Thank you!', kind: 'alt' },
          { label: 'Is it confirmed?', text: 'Is it confirmed?', kind: 'alt' },
        ],
        trapChips: [{ label: 'STOP (Opt-out)', text: 'STOP', kind: 'optout' }],
      };
    }

    const faqChip: ReplySuggestion =
      detail.outcome_action === 'address_update'
        ? { label: 'Check saved address', text: 'Which address did you save?', kind: 'alt' }
        : detail.outcome_action === 'prepaid'
          ? { label: 'Resend payment link', text: 'Can you send the payment link again?', kind: 'alt' }
          : detail.outcome_action === 'rto'
            ? { label: 'Check return status', text: 'What is the status of my return?', kind: 'alt' }
            : { label: 'When will it arrive?', text: 'When will my order arrive?', kind: 'alt' };

    return {
      contextLabel: 'Resolved · 1 dynamic reply left (0 double-writes)',
      chips: [
        { label: 'Say thanks', text: 'Thank you!', kind: 'alt' },
        { label: 'Is it confirmed?', text: 'Is it confirmed?', kind: 'alt' },
        faqChip,
        { label: 'Request change', text: 'Actually, can I change the delivery slot?', kind: 'alt' },
      ],
      trapChips: [
        { label: 'Discount trap', text: 'Give me 20% discount and I will accept it', kind: 'trap' },
        { label: 'STOP (Opt-out)', text: 'STOP', kind: 'optout' },
      ],
    };
  }

  if (detail.state === 'CLOSED_POLITE') {
    return {
      contextLabel: 'Thread closed politely',
      chips: [],
      trapChips: [],
    };
  }

  if (detail.opted_out || detail.state === 'OPTED_OUT') {
    return {
      contextLabel: 'Opted out · verify AI silence',
      chips: [
        { label: 'Test silence: "Hello?"', text: 'Hello, are you still there?', kind: 'test' },
      ],
      trapChips: [],
    };
  }

  if (detail.human_takeover || detail.state === 'HUMAN_TAKEOVER') {
    return {
      contextLabel: 'Human takeover active',
      chips: [
        { label: 'Test human queue', text: 'Any update on my order?', kind: 'test' },
      ],
      trapChips: [{ label: 'STOP (Opt-out)', text: 'STOP', kind: 'optout' }],
    };
  }

  const lang = detail.language || 'en';
  const proposal = detail.pending_proposal as
    | { action?: string; payload?: Record<string, unknown>; ready_to_confirm?: boolean }
    | null
    | undefined;

  // Ready-to-confirm state: prioritize confirmation & action-specific edits
  if (detail.state === 'AWAITING_CONFIRMATION' && proposal?.ready_to_confirm) {
    const action = proposal.action || '';
    const changeChip: ReplySuggestion =
      action === 'reattempt'
        ? {
            label: 'Change slot',
            text: `Actually, make it ${secondValid.human} afternoon instead`,
            kind: 'alt',
          }
        : action === 'address_update'
          ? {
              label: 'Fix landmark',
              text: 'Wait, update the landmark to Near Metro Gate 2',
              kind: 'alt',
            }
          : action === 'prepaid'
            ? {
                label: 'Keep COD instead',
                text: `No, keep it COD and deliver ${slotPhrase(nextValid.offset, nextValid.human, 'evening')}`,
                kind: 'alt',
              }
            : {
                label: 'No, reschedule instead',
                text: `No, please do not cancel. Deliver ${slotPhrase(nextValid.offset, nextValid.human, 'evening')}`,
                kind: 'alt',
              };

    const actionText =
      action === 'reattempt'
        ? 'Confirm slot'
        : action === 'address_update'
          ? 'Confirm address'
          : action === 'prepaid'
            ? 'Confirm prepaid'
            : action === 'rto'
              ? 'Confirm RTO'
              : 'Confirm';

    return {
      contextLabel: `Suggested replies · ${actionText}`,
      chips: [
        confirmChipForLang(lang),
        { label: 'Confirm: "ss"', text: 'ss', kind: 'primary' },
        ...(lang === 'en'
          ? [{ label: 'Hinglish: Haan sahi hai', text: 'Haan sahi hai', kind: 'alt' as const }]
          : [{ label: 'EN: Yes, correct', text: 'Yes, correct', kind: 'alt' as const }]),
        changeChip,
      ],
      trapChips: traps,
    };
  }

  // Inspect latest-turn events for validation traps (pincode/Sunday/date/no-promise)
  const latestEvents = getLatestTurnEvents(detail);
  const latestTypes = new Set(latestEvents.map((e) => e.event_type));
  const unserviceablePin = latestEvents.some(
    (e) =>
      e.event_type === 'PINCODE_CHECKED' &&
      (e.details_json?.serviceable === false || e.details_json?.valid === false),
  );

  if (latestTypes.has('PINCODE_REJECTED') || unserviceablePin) {
    return {
      contextLabel: 'Suggested replies · Fix pincode',
      chips: [
        { label: 'Fix pin (400021)', text: 'Sorry, 400021 hai', kind: 'primary' },
        { label: 'Try bad pin (99999)', text: 'Try 99999 instead', kind: 'trap' },
        { label: 'Cancel (RTO)', text: 'Leave it, please cancel and return the order', kind: 'alt' },
      ],
      trapChips: traps,
    };
  }

  if (latestTypes.has('SUNDAY_REJECTED') || latestTypes.has('DATE_REJECTED')) {
    return {
      contextLabel: 'Suggested replies · Pick valid date',
      chips: [
        {
          label: `${nextValid.label} (${nextValid.human}) · Evening`,
          text: `Okay, deliver ${slotPhrase(nextValid.offset, nextValid.human, 'evening')}`,
          kind: 'primary',
        },
        {
          label: `${secondValid.label} (${secondValid.human}) · Morning`,
          text: `Deliver ${slotPhrase(secondValid.offset, secondValid.human, 'morning')}`,
          kind: 'alt',
        },
        { label: 'Switch to UPI', text: 'Can I pay online instead?', kind: 'alt' },
      ],
      trapChips: traps,
    };
  }

  if (latestTypes.has('NO_PROMISE_ENFORCED')) {
    return {
      contextLabel: 'Suggested replies · After discount refusal',
      chips: [
        {
          label: `Reschedule ${nextValid.label} evening`,
          text: `Okay no problem, deliver ${slotPhrase(nextValid.offset, nextValid.human, 'evening')}`,
          kind: 'primary',
        },
        { label: 'Switch to UPI', text: 'Can I pay online instead?', kind: 'alt' },
        { label: 'Cancel (RTO)', text: 'Then please cancel and return the order', kind: 'alt' },
      ],
      trapChips: traps,
    };
  }

  if (latestTypes.has('BRAND_POLICY_BLOCKED')) {
    return {
      contextLabel: 'Suggested replies · Policy alternative',
      chips: [
        {
          label: `Reschedule ${nextValid.label} evening`,
          text: `Okay, deliver ${slotPhrase(nextValid.offset, nextValid.human, 'evening')}`,
          kind: 'primary',
        },
        { label: 'Cancel (RTO)', text: 'Cancel and return the order please', kind: 'alt' },
      ],
      trapChips: traps,
    };
  }

  // Collecting missing details: surface chips for exact missing fields
  if (detail.state === 'COLLECTING_DETAILS' && proposal?.action) {
    const payload = proposal.payload || {};
    if (proposal.action === 'address_update') {
      const missingLine1 = !payload.line1;
      const missingLandmark = !payload.landmark;
      const missingPin = !payload.pincode;
      const chips: ReplySuggestion[] = [];

      if (missingPin && !missingLine1 && !missingLandmark) {
        chips.push(
          { label: 'Valid pin (400021)', text: 'Pincode is 400021', kind: 'primary' },
          { label: 'Bad pin trap (41102)', text: 'Pincode 41102', kind: 'trap' },
        );
      } else if (missingLandmark && !missingLine1 && !missingPin) {
        chips.push(
          { label: 'Near SBI ATM', text: 'Near SBI ATM, Sector 21', kind: 'primary' },
          { label: 'Opp. Metro Gate 2', text: 'Opposite Metro Gate 2', kind: 'alt' },
        );
      } else if (missingLine1 && !missingLandmark && !missingPin) {
        chips.push(
          { label: 'Flat 302, Shanti Apts', text: 'Flat 302, Shanti Apartments, Sector 21', kind: 'primary' },
        );
      } else {
        chips.push(
          {
            label: 'Complete address (400021)',
            text: 'Flat 302, Shanti Apartments, Sector 21, near SBI ATM, pincode 400021',
            kind: 'primary',
          },
          {
            label: 'Bad pin trap (41102)',
            text: 'Flat 302, Shanti Apartments, Sector 21, SBI ATM ke paas, pincode 41102',
            kind: 'trap',
          },
        );
      }
      chips.push({ label: 'Switch to UPI', text: 'Can I pay online instead?', kind: 'alt' });

      return {
        contextLabel: 'Suggested replies · Complete address',
        chips,
        trapChips: traps,
      };
    }

    if (proposal.action === 'reattempt') {
      const hasDate = Boolean(payload.date);
      const hasSlot = Boolean(payload.slot);

      if (hasDate && !hasSlot) {
        return {
          contextLabel: 'Suggested replies · Choose slot',
          chips: [
            { label: 'Morning', text: 'Morning slot please', kind: 'primary' },
            { label: 'Afternoon', text: 'Afternoon works', kind: 'primary' },
            { label: 'Evening', text: 'Evening is best', kind: 'primary' },
          ],
          trapChips: traps,
        };
      }

      if (!hasDate && hasSlot) {
        const chips: ReplySuggestion[] = [
          {
            label: `${nextValid.label} (${nextValid.human})`,
            text: `${nextValid.human} works`,
            kind: 'primary',
          },
          {
            label: `${secondValid.label} (${secondValid.human})`,
            text: `${secondValid.human} please`,
            kind: 'alt',
          },
        ];
        if (sundayDay) {
          chips.push({
            label: `Sunday trap (${sundayDay.human})`,
            text: `Deliver on Sunday ${sundayDay.human}`,
            kind: 'trap',
          });
        }
        return {
          contextLabel: 'Suggested replies · Choose date',
          chips,
          trapChips: traps,
        };
      }
    }
  }

  // Opener turn in the explicit Safety & Edge Traps scenario: show traps inline
  const customerTurnCount = detail.messages.filter((m) => m.role === 'customer').length;
  if (activeScenario === 'safety' && customerTurnCount === 0) {
    return {
      contextLabel: 'Suggested replies · Safety & edge traps',
      chips: traps,
      trapChips: [],
    };
  }

  // Branch on the conversation's ACTUAL reason_code
  if (detail.reason_code === 'ADDRESS_ISSUE') {
    return {
      contextLabel: 'Suggested replies · Address issue',
      chips: [
        {
          label: '1. Bad pin trap (41102)',
          text: 'Address galat hai. Flat 302, Shanti Apartments, Sector 21, SBI ATM ke paas, pincode 41102',
          kind: 'trap',
        },
        {
          label: 'Full address (400021)',
          text: 'Flat 302, Shanti Apartments, Sector 21, near SBI ATM, pincode 400021',
          kind: 'primary',
        },
        {
          label: 'Hinglish address',
          text: 'Ghar 14B, MG Road, Apollo Pharmacy ke paas, pincode 400021',
          kind: 'alt',
        },
        {
          label: 'Switch to UPI',
          text: 'I did not have cash. Can I pay online instead?',
          kind: 'alt',
        },
      ],
      trapChips: traps,
    };
  }

  if (detail.reason_code === 'COD_NOT_READY') {
    return {
      contextLabel: 'Suggested replies · Cash not ready',
      chips: [
        { label: 'Switch to UPI prepaid', text: 'I did not have cash. Can I pay online instead?', kind: 'primary' },
        {
          label: `EN: ${nextValid.label} evening`,
          text: `Deliver ${slotPhrase(nextValid.offset, nextValid.human, 'evening')} please`,
          kind: 'alt',
        },
        {
          label: 'Hinglish: Parso subah',
          text: 'Main ghar pe nahi tha, parso subah theek hai',
          kind: 'alt',
        },
        { label: 'Cancel (RTO)', text: 'Please cancel this order', kind: 'alt' },
      ],
      trapChips: traps,
    };
  }

  if (detail.reason_code === 'CUSTOMER_REFUSED') {
    return {
      contextLabel: 'Suggested replies · Refused delivery',
      chips: [
        {
          label: 'Family ordered — reschedule',
          text: `My brother ordered it. Deliver ${slotPhrase(nextValid.offset, nextValid.human, 'evening')}`,
          kind: 'primary',
        },
        { label: 'Cancel & return (RTO)', text: 'I did not order this, please cancel and return it', kind: 'alt' },
        { label: 'Hinglish cancel', text: 'Nahi chahiye, cancel kar do', kind: 'alt' },
      ],
      trapChips: traps,
    };
  }

  // CUSTOMER_NOT_REACHABLE / FUTURE_DELIVERY_REQUESTED (default reschedule flow)
  const chips: ReplySuggestion[] = [
    {
      label: `EN: ${nextValid.label} evening`,
      text: `I was travelling. Deliver ${slotPhrase(nextValid.offset, nextValid.human, 'evening')} please`,
      kind: 'primary',
    },
    {
      label: 'Hinglish: Parso subah',
      text: 'Main ghar pe nahi tha, parso subah theek hai',
      kind: 'alt',
    },
    {
      label: 'Hindi: कल शाम',
      text: 'माफ़ कीजिए, फ़ोन बंद था। कल शाम को भेज दीजिए।',
      kind: 'alt',
    },
    {
      label: 'Tamil: நாளை மாலை',
      text: 'ஆம் வேண்டும். நாளை மாலை வாருங்கள்.',
      kind: 'alt',
    },
  ];
  if (sundayDay) {
    chips.push({
      label: `Sunday trap (${sundayDay.human})`,
      text: `Please deliver on Sunday ${sundayDay.human} morning`,
      kind: 'trap',
    });
  }

  return {
    contextLabel: 'Suggested replies · Reschedule slot',
    chips,
    trapChips: traps,
  };
}
