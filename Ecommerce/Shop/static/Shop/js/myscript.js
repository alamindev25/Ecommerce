function getCookie(name) {
  let cookieValue = null;
  if (document.cookie && document.cookie !== "") {
    const cookies = document.cookie.split(";");
    for (let i = 0; i < cookies.length; i++) {
      const cookie = cookies[i].trim();
      if (cookie.substring(0, name.length + 1) === name + "=") {
        cookieValue = decodeURIComponent(cookie.substring(name.length + 1));
        break;
      }
    }
  }
  return cookieValue;
}

function getCsrfToken() {
  const input = document.querySelector('[name="csrfmiddlewaretoken"]');
  if (input && input.value) return input.value;
  return getCookie("csrftoken");
}

// Initialize all category product carousels
$(document).ready(function () {
  $("#slider1, #slider2, #slider3, #slider4, #slider5").each(function () {
    const itemCount = $(this).children().length;
    $(this).owlCarousel({
      loop: itemCount > 4,
      margin: 16,
      nav: itemCount > 1,
      dots: false,
      autoplay: itemCount > 4,
      autoplayTimeout: 4500,
      autoplayHoverPause: true,
      responsiveClass: true,
      responsive: {
        0: { items: 1 },
        576: { items: 2 },
        768: { items: 3 },
        1024: { items: 4 },
      },
    });
  });
});

function updateCartSummaryDOM(data) {
  const formatTk = (v) => `Tk. ${Number(v).toFixed(2)}`;
  if ($("#amount").length) $("#amount").text(formatTk(data.amount));
  if ($("#discount-amount").length) $("#discount-amount").text(`- ${formatTk(data.discount_amount || 0)}`);
  if ($("#shipping-amount").length) {
    $("#shipping-amount").text(Number(data.shipping) === 0 ? "FREE" : formatTk(data.shipping));
  }
  if ($("#totalamount").length) $("#totalamount").text(formatTk(data.totalamount));
  if ($("#nav-cart-count").length && data.total_items !== undefined) {
    $("#nav-cart-count").text(data.total_items);
  }
}

function showPonnoalaToast(message, isError = false) {
  const container = $("#ponnoalaToastContainer");
  if (!container.length) return;
  const bgClass = isError ? "bg-danger text-white" : "bg-dark text-warning";
  const toastEl = $(
    `<div class="px-4 py-2 rounded-pill shadow-lg small fw-semibold ${bgClass} mb-2">${message}</div>`
  );
  container.append(toastEl);
  setTimeout(() => toastEl.fadeOut(300, () => toastEl.remove()), 2400);
}

// Back-to-top button visibility & smooth scroll
$(window).on("scroll", function () {
  if ($(this).scrollTop() > 360) {
    $("#backToTopBtn").css("display", "inline-flex");
  } else {
    $("#backToTopBtn").hide();
  }
});

$(document).on("click", "#backToTopBtn", function () {
  $("html, body").animate({ scrollTop: 0 }, 350);
});

// Cart increment (POST with CSRF)
$(document).on("click", ".plus-cart", function () {
  const btn = $(this);
  const id = btn.attr("pid");
  const qtyEl = btn.closest(".cart-qty-control").find(".cart-qty-value");
  const itemTotalEl = btn.closest(".cart-item-row").find(".item-line-total");

  $.ajax({
    type: "POST",
    url: "/pluscart/",
    headers: { "X-CSRFToken": getCsrfToken() },
    data: { prod_id: id },
    success: function (data) {
      qtyEl.text(data.quantity);
      itemTotalEl.text(`Tk. ${Number(data.item_total).toFixed(2)}`);
      updateCartSummaryDOM(data);
    },
    error: function (xhr) {
      const msg = xhr.responseJSON?.error || "Could not update cart quantity.";
      showPonnoalaToast(msg, true);
    },
  });
});

// Cart decrement (POST with CSRF)
$(document).on("click", ".minus-cart", function () {
  const btn = $(this);
  const id = btn.attr("pid");
  const row = btn.closest(".cart-item-row");
  const qtyEl = btn.closest(".cart-qty-control").find(".cart-qty-value");
  const itemTotalEl = row.find(".item-line-total");

  $.ajax({
    type: "POST",
    url: "/minuscart/",
    headers: { "X-CSRFToken": getCsrfToken() },
    data: { prod_id: id },
    success: function (data) {
      if (data.quantity === 0) {
        row.remove();
        if ($(".cart-item-row").length === 0) location.reload();
      } else {
        qtyEl.text(data.quantity);
        itemTotalEl.text(`Tk. ${Number(data.item_total).toFixed(2)}`);
      }
      updateCartSummaryDOM(data);
    },
  });
});

// Cart remove (POST with CSRF)
$(document).on("click", ".remove-cart", function (e) {
  e.preventDefault();
  const btn = $(this);
  const id = btn.attr("pid");
  const row = btn.closest(".cart-item-row");

  $.ajax({
    type: "POST",
    url: "/removecart/",
    headers: { "X-CSRFToken": getCsrfToken() },
    data: { prod_id: id },
    success: function (data) {
      row.remove();
      updateCartSummaryDOM(data);
      if ($(".cart-item-row").length === 0) {
        location.reload();
      }
    },
  });
});

// AJAX Wishlist Toggle
$(document).on("click", ".js-wishlist-toggle", function (e) {
  e.preventDefault();
  const btn = $(this);
  const prodId = btn.attr("data-pid");

  $.ajax({
    type: "POST",
    url: "/wishlist/toggle/",
    headers: {
      "X-CSRFToken": getCsrfToken(),
      "X-Requested-With": "XMLHttpRequest",
    },
    data: { prod_id: prodId },
    success: function (data) {
      const icon = btn.find("i");
      if (data.added) {
        btn.addClass("active");
        icon.removeClass("far").addClass("fas");
        showPonnoalaToast("Saved to your Wishlist!");
      } else {
        btn.removeClass("active");
        icon.removeClass("fas").addClass("far");
        showPonnoalaToast("Removed from Wishlist.");
      }
      if ($("#nav-wishlist-count").length) {
        $("#nav-wishlist-count").text(data.wishlist_count);
      }
    },
    error: function (xhr) {
      if (xhr.status === 403 || xhr.status === 401) {
        window.location.href = "/accounts/login/";
      }
    },
  });
});
