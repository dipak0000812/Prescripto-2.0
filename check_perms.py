backend_perms = {
    'create:care_requests',
    'read:own_care_requests',
    'withdraw:own_care_requests',
    'submit:provider_application',
    'read:provider_referrals',
    'respond:provider_referrals',
    'read:operator',
    'manage:providers',
    'manage:referrals',
    'view:admin_dashboard',
    'read:notifications',
}
print('Backend permissions:', backend_perms)

docs_perms = {
    'create:care_requests',
    'read:own_care_requests',
    'withdraw:own_care_requests',
    'submit:provider_application',
    'read:provider_referrals',
    'respond:provider_referrals',
    'read:operator',
    'manage:providers',
    'manage:referrals',
    'view:admin_dashboard',
    'read:notifications',
}
print('Docs permissions:', docs_perms)

print('Match:', backend_perms == docs_perms)