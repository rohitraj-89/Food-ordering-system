from django.shortcuts import render,redirect,HttpResponse
from django.core.paginator import Paginator, PageNotAnInteger, EmptyPage
from django.contrib.auth import authenticate, login, logout
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.views.decorators.csrf import csrf_protect

from fosapp.models import CustomUser, FoodItem, Cart,Order, OrderItem, Category,Tracking
from django.contrib.auth import get_user_model
from django.http import JsonResponse
import logging
import random
from django.shortcuts import get_object_or_404
from datetime import datetime
from django.db.models import Q
from django.contrib.auth.hashers import make_password
from django.db.models import Count
User = get_user_model()


def BASE(request):
       return render(request,'base.html')

def BASE1(request):
       return render(request,'base1.html')

def Index(request):
       return render(request,'index.html')


# =====================
# Team Members
# =====================

def TEAM(request):
    team_member = [
        {
            "id": "Rohit",
            "name": "Rohit",
            "gmail": "rohitraj66295@gmail.com",
            "college_name": "L.N. Mishra College of Business Management",
            "session": "2023–2026",
            "section": "B",
            "roll_number": "235092",
            "linkedin": "https://www.linkedin.com/in/rohit-raj-192706336/",
            "instagram": None,
        },
    ]

    return render(request, "team.html", {"team_members": team_member})




def Menu(request):
    food_list = FoodItem.objects.all().order_by('-created_at')
    ct_list = Category.objects.annotate(food_count=Count('fooditem'))  # Count related FoodItems

    # Pagination logic
    paginator = Paginator(food_list, 12)
    page_number = request.GET.get('page')
    fl = paginator.get_page(page_number)

    context = {
        'fl': fl,
        'ct_list': ct_list,  # now each category has 'food_count'
    }
    return render(request, 'menu.html', context)

def category_foods(request, category_id):
    ct_list = Category.objects.annotate(food_count=Count('fooditem'))
    category = get_object_or_404(Category, id=category_id)
    food_list = FoodItem.objects.filter(category=category).order_by('-created_at')

    paginator = Paginator(food_list, 12)  # Show 12 items per page
    page_number = request.GET.get('page')
    fl = paginator.get_page(page_number)

    context = {
        'category': category,
        'fl': fl,
        'ct_list': ct_list,
    }
    return render(request, 'category_items.html', context)

def food_detail(request, item_id):
    item = get_object_or_404(FoodItem, id=item_id)
    context = {
        'item': item
    }
    return render(request, 'food_detail.html', context)

def ABOUTUS(request):
    return render(request, 'aboutus.html')


def CONTACTUS(request):
    return render(request, 'contactus.html')

def search_results(request):
    query = request.GET.get('query', '')
    food_items = FoodItem.objects.filter(
        Q(name__icontains=query) |
        Q(description__icontains=query) |
        Q(category__name__icontains=query)
    ).order_by('-created_at')

    paginator = Paginator(food_items, 6)
    page = request.GET.get('page')
    fl = paginator.get_page(page)

    # Add category list if needed in sidebar
    ct_list = Category.objects.annotate(food_count=Count('fooditem'))

    return render(request, 'search_results.html', {
        'fl': fl,
        'query': query,
        'ct_list': ct_list,
    })


@login_required
def add_to_cart(request, item_id):
    item = get_object_or_404(FoodItem, id=item_id)

    if request.method == "POST":
        quantity = int(request.POST.get('quantity', 1))

        cart_item, created = Cart.objects.get_or_create(user=request.user, food_item=item)

        if not created:
            cart_item.quantity += quantity  # increase existing quantity
            messages.success(request, f"{item.name} quantity updated in your cart.")
        else:
            cart_item.quantity = quantity  # set quantity if new
            messages.success(request, f"{item.name} has been added to your cart.")

        cart_item.save()

    return redirect('menu')

@login_required
def cart_view(request):
    cart_items = Cart.objects.filter(user=request.user)
    total = sum(item.total_price() for item in cart_items)

    return render(request, 'cart.html', {
        'cart_items': cart_items,
        'total': total,
    })




@login_required
@csrf_protect
def update_cart(request, item_id):
    cart_item = get_object_or_404(Cart, id=item_id, user=request.user)
    if request.method == 'POST':
        quantity = int(request.POST.get('quantity'))
        cart_item.quantity = quantity
        cart_item.save()
        messages.success(request, "Quantity updated.")
    return redirect('cart')

@login_required
@csrf_protect
def remove_cart_item(request, item_id):
    cart_item = get_object_or_404(Cart, id=item_id, user=request.user)
    cart_item.delete()
    messages.success(request, "Item removed from cart.")
    return redirect('cart')





@login_required
@csrf_protect
def checkout(request):
    cart_items = Cart.objects.filter(user=request.user)
    total = sum(item.total_price() for item in cart_items)

    # Avoid reusing discount from previous cart/session.
    # Coupon session values must only apply to the same cart contents.
    cart_sig = ','.join(
        f"{ci.food_item_id}:{ci.quantity}" for ci in cart_items.order_by('food_item_id')
    )
    if request.session.get('coupon_cart_sig') != cart_sig:
        for k in ['applied_coupon', 'discount_amount', 'final_total', 'coupon_cart_sig']:
            if k in request.session:
                del request.session[k]


    # line items for UI
    line_items = [
        {
            'item': ci,
            'unit_price': ci.food_item.price + 200,
            'line_total': ci.quantity * (ci.food_item.price + 200),
        }
        for ci in cart_items
    ]

    # Prefer coupon computed in cart (session).
    applied_coupon = request.session.get('applied_coupon')
    discount_amount = request.session.get('discount_amount', 0) or 0
    final_total = request.session.get('final_total', total) or total

    if request.method == 'POST':
        billing_address = request.POST.get('billing_address')
        delivery_address = request.POST.get('delivery_address')
        payment_method = request.POST.get('payment_method')
        transaction_id = request.POST.get('transaction_id') if payment_method != 'COD' else None

        if not all([billing_address, delivery_address, payment_method]):
            messages.error(request, "All fields are required.")
            return redirect('checkout')

        latest_order = Order.objects.order_by('-id').first()
        order_number = f"ORD{latest_order.id + 1:04d}" if latest_order else "ORD0001"

        order = Order.objects.create(
            user=request.user,
            billing_address=billing_address,
            delivery_address=delivery_address,
            modeofpayment=payment_method,
            total_amount=final_total,
            order_number=order_number,
            transaction_id=transaction_id
        )

        for cart_item in cart_items:
            OrderItem.objects.create(
                order=order,
                food_item=cart_item.food_item,
                quantity=cart_item.quantity,
                price=cart_item.food_item.price
            )

        cart_items.delete()
        return redirect('order_success', order_number=order.order_number)

    # Merchant UPI details (fixed). Amount must reflect discount.
    upi_vpa = '8292556008@ptsbi'
    upi_merchant_name = 'FoodOrdering'
    upi_currency = 'INR'

    # total may be Decimal; discount_amount may be float from session.
    final_total = max(float(total) - float(discount_amount), 0)

    upi_qr_url = (

        "upi://pay?pa=" + str(upi_vpa) +
        "&pn=" + str(upi_merchant_name) +
        "&am=" + str(final_total) +
        "&cu=" + str(upi_currency)
    )
    upi_qr_url = upi_qr_url.replace(' ', '')

    return render(request, 'checkout.html', {
        'cart_items': cart_items,
        'total': total,
        'line_items': line_items,
        'upi_qr_url': upi_qr_url,
        'discount_amount': discount_amount,
        'final_total': final_total,
        'applied_coupon': applied_coupon,
    })


def apply_coupon(request):
    if request.method != 'POST':
        return JsonResponse({'status': 'error', 'message': 'Invalid request method.'}, status=400)

    coupon_code = (request.POST.get('coupon_code') or '').strip()
    if not coupon_code:
        return JsonResponse({'status': 'error', 'message': 'Enter coupon code.'}, status=400)

    # Supported coupons:
    # 10 -> 10% , 20 -> 20% , 99 -> 99% (capped so total never goes below 0)
    discount_percent_map = {'10': 10, '20': 20, '99': 99}
    percent = discount_percent_map.get(coupon_code)
    if percent is None:
        # allow forms like "DIS10"? keep strict for now
        return JsonResponse({'status': 'error', 'message': 'Invalid coupon. Use 10, 20, or 99.'}, status=400)

    cart_items = Cart.objects.filter(user=request.user)
    total = sum(item.total_price() for item in cart_items)

    discount_amount = (total * percent) / 100
    final_total = max(total - discount_amount, 0)

    # Bind the discount to the current cart signature.
    cart_sig = ','.join(
        f"{ci.food_item_id}:{ci.quantity}" for ci in cart_items.order_by('food_item_id')
    )

    request.session['coupon_cart_sig'] = cart_sig
    request.session['applied_coupon'] = coupon_code
    request.session['discount_amount'] = float(discount_amount)
    request.session['final_total'] = float(final_total)


    return JsonResponse({
        'status': 'success',
        'message': f'{percent}% discount applied.',
        'discount_amount': float(discount_amount),
        'final_total': float(final_total),
    })
    total = sum(item.total_price() for item in cart_items)
    line_items = [
        {
            'item': ci,
            'unit_price': ci.food_item.price + 200,
            'line_total': ci.quantity * (ci.food_item.price + 200),
        }
        for ci in cart_items
    ]

    # Prefer coupon computed in cart (session).
    applied_coupon = request.session.get('applied_coupon')
    discount_amount = request.session.get('discount_amount', 0) or 0
    final_total = request.session.get('final_total', total) or total

    if request.method == 'POST':
        billing_address = request.POST.get('billing_address')
        delivery_address = request.POST.get('delivery_address')
        payment_method = request.POST.get('payment_method')
        transaction_id = request.POST.get('transaction_id') if payment_method != 'COD' else None

        if not all([billing_address, delivery_address, payment_method]):
            messages.error(request, "All fields are required.")
            return redirect('checkout')

        latest_order = Order.objects.order_by('-id').first()
        order_number = f"ORD{latest_order.id + 1:04d}" if latest_order else "ORD0001"

        # Create Order using final_total from cart.
        order = Order.objects.create(
            user=request.user,
            billing_address=billing_address,
            delivery_address=delivery_address,
            modeofpayment=payment_method,
            total_amount=final_total,
            order_number=order_number,
            transaction_id=transaction_id
        )



        # Create OrderItems
        for cart_item in cart_items:
            OrderItem.objects.create(
                order=order,
                food_item=cart_item.food_item,
                quantity=cart_item.quantity,
                price=cart_item.food_item.price  # save current price
            )

        # Clear cart
        cart_items.delete()

        return redirect('order_success', order_number=order.order_number)

    # Merchant UPI details (fixed). Amount must reflect discount.
    upi_vpa = '8292556008@ptsbi'
    upi_merchant_name = 'FoodOrdering'
    upi_currency = 'INR'

    final_total = max(total - discount_amount, 0)

    upi_qr_url = (
        "upi://pay?pa=" + str(upi_vpa) +
        "&pn=" + str(upi_merchant_name) +
        "&am=" + str(final_total) +
        "&cu=" + str(upi_currency)
    )
    upi_qr_url = upi_qr_url.replace(' ', '')

    return render(request, 'checkout.html', {
        'cart_items': cart_items,
        'total': total,
        'line_items': line_items,
        'upi_qr_url': upi_qr_url,
        'discount_amount': discount_amount,
        'final_total': final_total,
        'applied_coupon': applied_coupon,
    })




@login_required
def order_success(request, order_number):
    order = get_object_or_404(Order, order_number=order_number, user=request.user)
    return render(request, 'order_success.html', {'order': order})

@login_required
def order_history(request):
    orders = Order.objects.filter(user=request.user).order_by('-ordered_on')
    return render(request, 'order_history.html', {'orders': orders})

@login_required
def order_detail(request, order_id):
    tracking_history = Tracking.objects.filter(order=order_id).order_by('updated_at')
    order = Order.objects.get(id=order_id, user=request.user)
    return render(request, 'order_detail.html', {'order': order,'tracking_history':tracking_history})
    
@login_required
def cancel_order(request, order_id):
    order = get_object_or_404(Order, id=order_id, user=request.user)

    # Allow cancel only if status is Pending or Processing
    if order.status in ['Pending', 'Processing']:
        order.status = 'Cancelled'
        order.save()
        messages.success(request, "Your order has been cancelled successfully.")
    else:
        messages.warning(request, "You can't cancel this order at this stage.")

    return redirect('order_history')

def foodtype_view(request, foodtype):
    ct_list = Category.objects.annotate(food_count=Count('fooditem'))
    food_list = FoodItem.objects.filter(foodtype=foodtype, is_available=True).order_by('-created_at')
    paginator = Paginator(food_list, 6)  # Paginate with 6 items per page
    page = request.GET.get('page')
    fl = paginator.get_page(page)
    return render(request, 'food_by_type.html', {'fl': fl, 'foodtype': foodtype,'ct_list': ct_list})

def Registerusers(request):    
    if request.method == "POST":
        # Retrieve form data from the POST request
        
        profile_pic = request.FILES.get('profile_pic')
        firstname = request.POST.get('firstname')
        lastname = request.POST.get('lastname')
        contactnumber = request.POST.get('contactnumber')
        email = request.POST.get('email')
        username = request.POST.get('username')
        password = request.POST.get('password')

        # Check for existing email or username
        if CustomUser.objects.filter(email=email).exists():
            messages.warning(request, 'Email already exists.')
            return redirect('registration')

        if CustomUser.objects.filter(username=username).exists():
            messages.warning(request, 'Username already exists.')
            return redirect('registration')

        try:
            # Create new user
            user = CustomUser(
                profile_pic=profile_pic,
                first_name=firstname,
                last_name=lastname,
                username=username,
                email=email,
                user_type=2,
                mobilenumber=contactnumber,  
            )
            user.set_password(password)
            user.save()
            messages.success(request, 'Your are register successfully!')
            return redirect('registration')

        

        except Exception as e:
            messages.error(request, f'An error occurred: {str(e)}')
            return redirect('registration')

    return render(request, 'registration.html')



def LOGIN(request):
    return render(request,'login.html')



def doLogin(request):
    if request.method == 'POST':
        username = request.POST.get('username')
        password = request.POST.get('password')

        user = authenticate(request, username=username, password=password)

        if user is not None:
            if user.is_active:
                login(request, user)
                if user.user_type == '1':
                    return redirect('dashboard')
                elif user.user_type == '2':
                    return redirect('index')
                else:
                    messages.error(request, 'Invalid user type.')
            else:
                messages.error(request, 'Account is inactive.')
        else:
            messages.error(request, 'Invalid username or password.')

        return redirect('login')

    messages.error(request, 'Invalid request method.')
    return redirect('login')

def doLogout(request):
    logout(request)
    return redirect('login')

def reset_password(request):
    if request.method == "POST":
        email = request.POST.get('email')
        mobile = request.POST.get('mobile')
        new_password = request.POST.get('newpassword')
        
        try:
            user = CustomUser.objects.get(email=email, mobilenumber=mobile)
            user.password = make_password(new_password)  # Hash the new password
            user.save()
            messages.success(request, "Your password has been successfully changed.")
            return redirect('reset_password')  # Redirect to login page
        except CustomUser.DoesNotExist:
            messages.error(request, "Invalid email or mobile number.")
    
    return render(request, 'reset_password.html')


@login_required(login_url='/')
def PROFILE(request):
    user = CustomUser.objects.get(id=request.user.id)

    if user.user_type == '1':
        return render(request, 'profile.html', {'user': user})
    
    if user.user_type == '2':
        return render(request, 'user-profile.html', {'user': user})

@login_required(login_url = '/')
def PROFILE_UPDATE(request):
    if request.method == "POST":
        profile_pic = request.FILES.get('profile_pic')
        first_name = request.POST.get('first_name')
        last_name = request.POST.get('last_name')
        mobilenumber = request.POST.get('mobilenumber')
        
        

        try:
            customuser = CustomUser.objects.get(id = request.user.id)
            customuser.first_name = first_name
            customuser.last_name = last_name
            customuser.mobilenumber = mobilenumber
            

            
            if profile_pic !=None and profile_pic != "":
               customuser.profile_pic = profile_pic
            customuser.save()
            messages.success(request,"Your profile has been updated successfully")
            return redirect('profile')

        except:
            messages.error(request,"Your profile updation has been failed")
    return render(request, 'profile.html')


@login_required(login_url='/')
def CHANGE_PASSWORD(request):
    user = CustomUser.objects.get(id=request.user.id)

    if request.method == "POST":
        current = request.POST["cpwd"]
        new_pas = request.POST["npwd"]

        if user.check_password(current):
            user.set_password(new_pas)
            user.save()
            messages.success(request, 'Password changed successfully!')

            # Re-login user
            login(request, user)
            return redirect("change_password")
        else:
            messages.error(request, 'Current password is incorrect.')
            return redirect("change_password")

    # Choose template based on user_type
    if user.user_type == '1':
        return render(request, 'change-password.html', {"data": user})
    elif user.user_type == '2':
        return render(request, 'user-change-password.html', {"data": user})

    

def Dashboard(request):
    reguser_count = CustomUser.objects.filter(user_type='2').count()
    fi_count = FoodItem.objects.count()
    cat_count = Category.objects.count()
    neworder = Order.objects.filter(status='Pending').count()
    proorder = Order.objects.filter(status='Processing').count()
    preorder = Order.objects.filter(status='Preparing').count()
    otworder = Order.objects.filter(status='Ontheway').count()
    delorder = Order.objects.filter(status='Delivered').count()
    canorder = Order.objects.filter(status='Cancelled').count()
    allorder = Order.objects.count()
    context = {'fi_count':fi_count,
    'cat_count': cat_count,
    'neworder': neworder,
    'proorder': proorder, 
    'otworder': otworder, 
    'delorder':delorder,
    'canorder':canorder,
    'allorder':allorder,
    'reguser_count':reguser_count,
    'preorder':preorder,

    }
    return render(request,'dashboard.html', context)