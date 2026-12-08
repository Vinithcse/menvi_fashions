from django.db import migrations, models


def add_postgresql_search_indexes(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    schema_editor.execute(
        "CREATE INDEX IF NOT EXISTS store_product_name_fts_idx "
        "ON store_product USING GIN "
        "(to_tsvector('simple'::regconfig, COALESCE(name::text, ''))) "
        "WHERE available = TRUE"
    )
    schema_editor.execute(
        "CREATE INDEX IF NOT EXISTS store_category_name_fts_idx "
        "ON store_category USING GIN "
        "(to_tsvector('simple'::regconfig, COALESCE(name::text, '')))"
    )


def remove_postgresql_search_indexes(apps, schema_editor):
    if schema_editor.connection.vendor != 'postgresql':
        return
    schema_editor.execute('DROP INDEX IF EXISTS store_product_name_fts_idx')
    schema_editor.execute('DROP INDEX IF EXISTS store_category_name_fts_idx')


class Migration(migrations.Migration):

    dependencies = [
        ('store', '0016_otpverification_request_ip_hash'),
    ]

    operations = [
        migrations.AddField(
            model_name='businesssettings',
            name='delivery_days_min',
            field=models.PositiveSmallIntegerField(
                default=3,
                help_text='Minimum estimated delivery time shown after a valid PIN check.',
            ),
        ),
        migrations.AddField(
            model_name='businesssettings',
            name='delivery_days_max',
            field=models.PositiveSmallIntegerField(
                default=4,
                help_text='Maximum estimated delivery time shown after a valid PIN check.',
            ),
        ),
        migrations.AddField(
            model_name='businesssettings',
            name='free_delivery_all_pincodes',
            field=models.BooleanField(
                default=True,
                help_text='Offer free delivery to every syntactically valid Indian PIN code.',
            ),
        ),
        migrations.RunPython(add_postgresql_search_indexes, remove_postgresql_search_indexes),
    ]
