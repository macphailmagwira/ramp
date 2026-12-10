from src.db.base import Base


def test_every_table_linked_to_account_cascades():
    linked = [
        (table.name, fk.ondelete)
        for table in Base.metadata.tables.values()
        for fk in table.foreign_keys
        if fk.target_fullname == "account.id"
    ]
    assert linked
    assert all(ondelete == "CASCADE" for _, ondelete in linked), linked


def test_feature_cascades_with_workspace():
    foreign_keys = list(Base.metadata.tables["feature"].foreign_keys)
    assert len(foreign_keys) == 1
    assert foreign_keys[0].target_fullname == "workspace.id"
    assert foreign_keys[0].ondelete == "CASCADE"
