export interface SampleTranscript {
  id: string
  label: string
  customer: string
  agent: string
  transcript: string
}

export const SAMPLE_TRANSCRIPTS: SampleTranscript[] = [
  {
    id: 'billing',
    label: 'Billing dispute',
    customer: 'Andriy M.',
    agent: 'Olena K.',
    transcript: `Agent: Thank you for calling NovaPay support, my name is Olena. How can I help you today?
Customer: Hello. I was charged twice for my November invoice and I am really frustrated about it.
Agent: I am sorry about that. Let me check your account and the last two payments right now.
Customer: I want a refund for the duplicate charge today. Otherwise I will cancel my subscription.
Agent: I will send you a corrected invoice today and I will escalate the refund to our billing team.
Customer: Okay, thank you. Please call me back when the refund is done.`,
  },
  {
    id: 'technical',
    label: 'Tech support resolved',
    customer: 'Iryna P.',
    agent: 'Dmytro S.',
    transcript: `Agent: Good morning, support team, Dmytro speaking. What can I help you with?
Customer: Hi, the mobile app crashes every time I try to log in with my new password.
Agent: Let me check the latest error reports for your account. Is the app updated to the latest version?
Customer: Yes, I installed the update this morning but the login is still broken.
Agent: I will send you a reset link and a short setup guide right now. Could you try signing in again?
Customer: It works now, thank you so much. Great support, I really appreciate it.`,
  },
  {
    id: 'churn',
    label: 'Cancellation save',
    customer: 'Serhiy B.',
    agent: 'Olena K.',
    transcript: `Agent: Hi, thank you for calling. You mentioned you want to close your account?
Customer: Yes. The delivery was late again and the last package arrived damaged. This is unacceptable.
Agent: I understand how frustrating that is. Let me check the shipment and see what compensation we can offer.
Customer: I am disappointed and I want to cancel. I will switch to a competitor unless this is fixed today.
Agent: I will arrange a free replacement delivery today and I will escalate the complaint to my manager for a discount.
Customer: Fine, but please call me back when the replacement is shipped.`,
  },
  {
    id: 'onboarding',
    label: 'Onboarding call',
    customer: 'Natalia V.',
    agent: 'Dmytro S.',
    transcript: `Agent: Welcome to the onboarding session. Today I will help you set up your workspace.
Customer: Thank you. I managed to install the desktop app and configure my profile, but I cannot activate the team plan.
Agent: Let me look at your workspace settings. I will send you an activation link for the team plan.
Customer: Great, the activation link works. Everything is set up and the dashboard looks good.
Agent: Perfect. I will follow up by email with a getting started tutorial and a checklist for your team.
Customer: Sounds good, thank you for the help.`,
  },
]
