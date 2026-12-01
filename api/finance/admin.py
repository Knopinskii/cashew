# Nothing from finance is registered on purpose: the default admin lists every
# user's rows in one table, so a superuser would read everyone's spending.
# Look at your own data through the app; add a model here only together with a
# get_queryset() that filters by owner.
