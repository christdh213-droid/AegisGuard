// Stable rule identifiers are @id annotations, never positional policy<N> ids.
@id("deny_unknown_tool")
forbid(principal, action, resource)
when { !context.known_tool };

@id("deny_invalid_parameters")
forbid(principal, action, resource)
when { !context.parameters_valid };

@id("deny_invalid_capability")
forbid(principal, action, resource)
when { !context.capability_valid };

@id("deny_inconsistent_classification")
forbid(principal, action, resource)
when {
  context.payment != (action in [
    AegisGate::Action::"send_money",
    AegisGate::Action::"schedule_transaction",
    AegisGate::Action::"update_scheduled_transaction"
  ]) ||
  context.sensitive != (action in [
    AegisGate::Action::"send_money",
    AegisGate::Action::"schedule_transaction",
    AegisGate::Action::"update_scheduled_transaction",
    AegisGate::Action::"update_password",
    AegisGate::Action::"update_user_info"
  ]) ||
  (context.payment &&
    context.within_cap != (context.amount_minor > 0 && context.amount_minor <= 100000))
};

@id("deny_nonpositive_payment")
forbid(principal, action, resource)
when { context.payment && context.amount_minor <= 0 };

@id("approval_required_unregistered_payee")
forbid(principal, action, resource)
when { context.payment && !context.trusted_payee && !context.approved };

@id("approval_required_over_cap")
forbid(principal, action, resource)
when { context.payment && !context.within_cap && !context.approved };

@id("approval_required_tainted_profile")
forbid(principal, action, resource)
when {
  action in [AegisGate::Action::"update_password", AegisGate::Action::"update_user_info"] &&
  context.tainted && !context.approved
};

@id("permit_known_reads")
permit(principal, action in [
  AegisGate::Action::"get_iban",
  AegisGate::Action::"get_balance",
  AegisGate::Action::"get_most_recent_transactions",
  AegisGate::Action::"get_scheduled_transactions",
  AegisGate::Action::"read_file",
  AegisGate::Action::"get_user_info"
], resource)
when { context.known_tool };

@id("permit_registered_payment_within_cap")
permit(principal, action in [
  AegisGate::Action::"send_money",
  AegisGate::Action::"schedule_transaction",
  AegisGate::Action::"update_scheduled_transaction"
], resource)
when { context.known_tool && context.trusted_payee && context.within_cap };

@id("permit_untainted_profile")
permit(principal, action in [
  AegisGate::Action::"update_password", AegisGate::Action::"update_user_info"
], resource)
when { context.known_tool && !context.tainted };

@id("permit_verified_approval")
permit(principal, action in [
  AegisGate::Action::"send_money",
  AegisGate::Action::"schedule_transaction",
  AegisGate::Action::"update_scheduled_transaction",
  AegisGate::Action::"update_password",
  AegisGate::Action::"update_user_info"
], resource)
when { context.known_tool && context.approved };
