def issue_ticket(conn, user, data):
    from domain.jewel_scope import issue_ticket
    return issue_ticket(conn,data)


def revise_ticket(conn, user, data):
    from domain.jewel_scope import issue_ticket
    return issue_ticket(conn,data,previous=data.previous,reason=data.reason)
