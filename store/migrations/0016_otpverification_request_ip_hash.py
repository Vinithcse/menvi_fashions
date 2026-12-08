from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('store', '0015_product_color_hexes_productimage_is_primary_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='otpverification',
            name='request_ip_hash',
            field=models.CharField(blank=True, db_index=True, default='', max_length=64),
        ),
    ]
