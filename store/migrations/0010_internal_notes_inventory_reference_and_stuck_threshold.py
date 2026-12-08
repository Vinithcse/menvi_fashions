import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('store', '0009_sellersecurityprofile'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(model_name='productsizestock', name='sku', field=models.CharField(blank=True, default='', max_length=100)),
        migrations.AddField(model_name='orderitem', name='sku', field=models.CharField(blank=True, default='', max_length=100)),
        migrations.AddField(
            model_name='businesssettings',
            name='status_stuck_hours',
            field=models.PositiveSmallIntegerField(default=24, help_text='Hours before an in-progress order appears as delayed.'),
        ),
        migrations.AddField(
            model_name='inventorylog',
            name='order',
            field=models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='inventory_logs', to='store.order'),
        ),
        migrations.AlterField(
            model_name='inventorylog',
            name='reason',
            field=models.CharField(choices=[('damaged', 'Damaged'), ('restock', 'Restock'), ('correction', 'Correction'), ('sale', 'Sale'), ('return', 'Return'), ('cancelled_order', 'Order cancellation')], max_length=20),
        ),
        migrations.CreateModel(
            name='InternalOrderNote',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('body', models.TextField(max_length=4000)),
                ('created_at', models.DateTimeField(auto_now_add=True, db_index=True)),
                ('author', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='seller_order_notes', to=settings.AUTH_USER_MODEL)),
                ('order', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='internal_notes', to='store.order')),
            ],
            options={'ordering': ['created_at', 'pk']},
        ),
    ]
