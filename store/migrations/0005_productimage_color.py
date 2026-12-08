from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('store', '0004_otpverification_order_address_type_and_more'),
    ]

    operations = [
        migrations.AddField(
            model_name='productimage',
            name='color',
            field=models.CharField(blank=True, help_text='Optional color this image belongs to', max_length=50),
        ),
    ]
